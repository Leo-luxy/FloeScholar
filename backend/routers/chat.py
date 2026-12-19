"""论文问答与多讲解风格流式对话路由（支持选段、框选批注、图片/文件附件、动态上下文配额、读写笔记）。"""

from __future__ import annotations

import base64
import json
import re
import uuid
from pathlib import Path
from typing import Any, Optional

import fitz
from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse

from ..db import db_session, get_setting, increment_career_counter, utc_now_iso
from ..models import ChatMessageRequest, ChatSessionCreate, QuickAskRequest
from ..services.llm_gateway import (
    get_global_ai_rules_prefix,
    resolve_endpoint_with_auto_local,
    resolve_model_context_window,
    stream_chat_completion,
)
from .notes import _append_ai_section_to_markdown

router = APIRouter(prefix="/api", tags=["chat"])

# 解析形如 [[3.2 Attention · p.4 | paper_b12]] 的引用标签
CITATION_TAG_RE = re.compile(r"\[\[([^|\]]+)\|([^\]]+)\]\]")


def _extract_citations(content: str, block_lookup: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    seen: set[str] = set()
    for m in CITATION_TAG_RE.finditer(content):
        label = m.group(1).strip()
        bid = m.group(2).strip()
        if bid in seen:
            continue
        seen.add(bid)
        blk = block_lookup.get(bid)
        page = blk["page_num"] if blk else 1
        if not blk:
            p_m = re.search(r"p\.?\s*(\d+)", label, re.IGNORECASE)
            if p_m:
                page = int(p_m.group(1))
        citations.append(
            {
                "label": label,
                "block_id": bid,
                "page": page,
            }
        )
    return citations


def _build_paper_context(
    paper_id: str,
    selected_block_id: str = "",
    selected_page: int | None = None,
    char_budget: int = 16000,
) -> tuple[str, dict[str, dict[str, Any]]]:
    with db_session() as conn:
        paper = conn.execute("SELECT title, authors, year, abstract, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        secs = conn.execute(
            "SELECT number_label, title_en, page_num, block_id, order_index FROM sections WHERE paper_id = ? ORDER BY order_index ASC",
            (paper_id,),
        ).fetchall()
        blocks = conn.execute(
            "SELECT id, page_num, order_index, block_type, text_en FROM blocks WHERE paper_id = ? AND is_hidden = 0 AND block_type != 'reference' ORDER BY order_index ASC",
            (paper_id,),
        ).fetchall()

    # 读取用户及 AI 已有阅读笔记摘要，供对话时直接读取参考
    notes_excerpt = ""
    if paper and paper["note_md_path"]:
        md_p = Path(paper["note_md_path"])
        if md_p.exists():
            raw_md = md_p.read_text(encoding="utf-8", errors="ignore").strip()
            if raw_md:
                notes_excerpt = raw_md[:3200]

    # 为每个块匹配所属章节名，方便模型生成准确的 [[Section · p.N | block_id]]
    sec_list = [dict(s) for s in secs]
    block_lookup: dict[str, dict[str, Any]] = {}
    formatted_lines: list[str] = []

    current_sec = "Abstract"
    sec_idx = 0
    for b in blocks:
        b_dict = dict(b)
        while sec_idx < len(sec_list) and sec_list[sec_idx]["block_id"] == b_dict["id"]:
            s_obj = sec_list[sec_idx]
            current_sec = f"{s_obj['number_label']} {s_obj['title_en']}".strip()
            sec_idx += 1
        b_dict["section_name"] = current_sec
        block_lookup[b_dict["id"]] = b_dict

    # 选择最相关上下文：优先当前页/选中块周边 + 论文前部摘要引言，按模型上下文动态缩放预算
    picked_ids: set[str] = set()
    chosen_blocks: list[dict[str, Any]] = []
    block_list = list(block_lookup.values())

    if selected_block_id and selected_block_id in block_lookup:
        center_order = block_lookup[selected_block_id]["order_index"]
        for b in block_list:
            if abs(b["order_index"] - center_order) <= 10:
                picked_ids.add(b["id"])
                chosen_blocks.append(b)
    elif selected_page:
        for b in block_list:
            if abs(b["page_num"] - selected_page) <= 1:
                picked_ids.add(b["id"])
                chosen_blocks.append(b)

    for b in block_list:
        if b["id"] not in picked_ids:
            chosen_blocks.append(b)
            picked_ids.add(b["id"])

    chosen_blocks.sort(key=lambda x: x["order_index"])
    used = 0
    for b in chosen_blocks:
        txt = (b["text_en"] or "").strip()
        if not txt:
            continue
        line = f"[{b['section_name']} · p.{b['page_num']} | {b['id']}] {txt}"
        if used + len(line) > char_budget and b["page_num"] != selected_page and b["id"] != selected_block_id:
            continue
        formatted_lines.append(line)
        used += len(line)

    notes_block = f"\n\n【当前已有的本地阅读笔记（可供随时查阅参考）】：\n{notes_excerpt}\n" if notes_excerpt else ""
    header = (
        f"论文标题：{paper['title']}\n摘要：{paper['abstract']}{notes_block}\n"
        f"以下为论文带有精确段落锚点的节选内容（引用时请严格使用 [[章节名 · p.页码 | block_id]] 格式）：\n"
    )
    return header + "\n".join(formatted_lines), block_lookup


@router.post("/chat/extract-attachment")
async def extract_chat_attachment(file: UploadFile = File(...)) -> dict[str, Any]:
    """纯内存解析聊天上传的图片或文档附件（PDF/Markdown/代码/TXT），不向磁盘留下任何临时文件。"""
    raw = await file.read()
    filename = file.filename or "attachment"
    mime = (file.content_type or "").lower()
    ext = Path(filename).suffix.lower()

    if mime.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
        if len(raw) > 8 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="单张图片附件不能超过 8MB")
        out_mime = mime if mime.startswith("image/") else ("image/jpeg" if ext in {".jpg", ".jpeg"} else "image/png")
        data_url = f"data:{out_mime};base64,{base64.b64encode(raw).decode('ascii')}"
        return {
            "name": filename,
            "kind": "image",
            "mime_type": out_mime,
            "size": len(raw),
            "text_content": "",
            "image_data_url": data_url,
            "preview": f"图片 · {round(len(raw)/1024, 1)} KB",
        }

    if ext == ".pdf" or mime == "application/pdf":
        try:
            doc = fitz.open(stream=raw, filetype="pdf")
            pages_txt = []
            for p_idx in range(min(25, len(doc))):
                t = doc[p_idx].get_text("text").strip()
                if t:
                    pages_txt.append(f"[附件第 {p_idx + 1} 页]\n{t}")
            doc.close()
            extracted = "\n\n".join(pages_txt)[:20000]
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"PDF 解析失败: {exc}") from exc
        return {
            "name": filename,
            "kind": "file",
            "mime_type": "application/pdf",
            "size": len(raw),
            "text_content": extracted,
            "image_data_url": "",
            "preview": extracted[:160],
        }

    # 普通文本 / Markdown / 代码 / CSV / JSON
    try:
        text_val = raw.decode("utf-8", errors="ignore")[:24000]
    except Exception:
        text_val = ""
    return {
        "name": filename,
        "kind": "file",
        "mime_type": mime or "text/plain",
        "size": len(raw),
        "text_content": text_val,
        "image_data_url": "",
        "preview": text_val[:160],
    }


@router.get("/papers/{paper_id}/chat/context-usage")
async def get_chat_context_usage(
    paper_id: str,
    session_id: Optional[str] = Query(None),
    provider: Optional[str] = Query(None),
    model: Optional[str] = Query(None),
) -> dict[str, Any]:
    """估算当前模型在指定会话下已用上下文与剩余空间，供对话栏小圆环实时渲染。"""
    cfg = await resolve_endpoint_with_auto_local("qa", provider_override=provider or None, model_override=model or None)
    ctx_limit = await resolve_model_context_window(cfg)
    model_name = cfg["model"] if cfg else "未配置模型"

    rows = []
    if session_id and session_id != "pending":
        with db_session() as conn:
            rows = conn.execute(
                "SELECT role, content, context_items_json, attachments_json, prompt_tokens, completion_tokens "
                "FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()

    # 未开始对话（无会话或会话内暂无消息）时，上下文占用归零
    if not rows:
        return {
            "model": model_name,
            "context_limit": ctx_limit,
            "used_tokens": 0,
            "used_pct": 0.0,
            "remaining_tokens": ctx_limit,
            "remaining_pct": 100.0,
        }

    # 优先采用最近一条有效助手回复的真实 prompt_tokens + completion_tokens，并累加其后的新增消息估算
    last_real_idx = -1
    base_real_tokens = 0
    for idx in range(len(rows) - 1, -1, -1):
        r = rows[idx]
        if r["role"] == "assistant" and int(r["prompt_tokens"] or 0) > 0:
            last_real_idx = idx
            base_real_tokens = int(r["prompt_tokens"] or 0) + int(r["completion_tokens"] or 0)
            break

    if last_real_idx >= 0:
        extra_chars = 0
        for r in rows[last_real_idx + 1:]:
            extra_chars += (
                len(r["content"] or "")
                + min(2400, len(r["context_items_json"] or ""))
                + min(3200, len(r["attachments_json"] or ""))
            )
        computed_tokens = base_real_tokens + (extra_chars // 3)
    else:
        paper_budget = min(40000, max(11500, int(ctx_limit * 0.65)))
        paper_ctx, _ = _build_paper_context(paper_id, char_budget=paper_budget)
        rules_prefix = get_global_ai_rules_prefix()
        history_chars = 0
        for r in rows:
            history_chars += (
                len(r["content"] or "")
                + min(2400, len(r["context_items_json"] or ""))
                + min(3200, len(r["attachments_json"] or ""))
            )
        used_chars = len(rules_prefix) + len(paper_ctx) + history_chars + 900
        computed_tokens = used_chars // 3

    used_tokens = min(ctx_limit, max(1, computed_tokens))
    used_pct = round((used_tokens / max(1, ctx_limit)) * 100, 1)
    remaining_tokens = max(0, ctx_limit - used_tokens)
    remaining_pct = round((remaining_tokens / max(1, ctx_limit)) * 100, 1)
    return {
        "model": model_name,
        "context_limit": ctx_limit,
        "used_tokens": used_tokens,
        "used_pct": used_pct,
        "remaining_tokens": remaining_tokens,
        "remaining_pct": remaining_pct,
    }


@router.get("/papers/{paper_id}/chat/sessions")
def list_chat_sessions(paper_id: str) -> dict[str, Any]:
    with db_session() as conn:
        sessions = conn.execute(
            "SELECT * FROM chat_sessions WHERE paper_id = ? ORDER BY updated_at DESC", (paper_id,)
        ).fetchall()
        out = []
        for s in sessions:
            msgs = conn.execute(
                "SELECT * FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC", (s["id"],)
            ).fetchall()
            parsed_msgs = []
            for m in msgs:
                try:
                    cits = json.loads(m["citations_json"] or "[]")
                except Exception:
                    cits = []
                try:
                    ctx_items = json.loads(m["context_items_json"] or "[]")
                except Exception:
                    ctx_items = []
                try:
                    att_items = json.loads(m["attachments_json"] or "[]")
                except Exception:
                    att_items = []
                parsed_msgs.append(
                    {
                        "id": m["id"],
                        "role": m["role"],
                        "content": m["content"],
                        "citations": cits,
                        "reasoning_text": m["reasoning_text"] or "",
                        "persona": m["persona"] or "standard",
                        "model_used": m["model_used"] or "",
                        "image_data_url": m["image_data_url"] or "",
                        "context_items": ctx_items,
                        "attachments": att_items,
                        "prompt_tokens": m["prompt_tokens"] or 0,
                        "completion_tokens": m["completion_tokens"] or 0,
                        "created_at": m["created_at"],
                    }
                )
            out.append(
                {
                    "id": s["id"],
                    "paper_id": s["paper_id"],
                    "title": s["title"],
                    "created_at": s["created_at"],
                    "updated_at": s["updated_at"],
                    "messages": parsed_msgs,
                }
            )
        return {"sessions": out}


@router.post("/papers/{paper_id}/chat/sessions")
def create_chat_session(paper_id: str, payload: ChatSessionCreate) -> dict[str, Any]:
    sid = str(uuid.uuid4())[:12]
    now = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM papers WHERE id = ?", (paper_id,)).fetchone():
            raise HTTPException(status_code=404, detail="论文不存在")
        conn.execute(
            "INSERT INTO chat_sessions (id, paper_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (sid, paper_id, payload.title.strip() or "新对话", now, now),
        )
    return {"session": {"id": sid, "paper_id": paper_id, "title": payload.title, "created_at": now, "updated_at": now, "messages": []}}


@router.delete("/chat/sessions/{session_id}")
def delete_chat_session(session_id: str) -> dict[str, Any]:
    with db_session() as conn:
        conn.execute("DELETE FROM chat_sessions WHERE id = ?", (session_id,))
    return {"ok": True}


@router.post("/papers/{paper_id}/chat/stream")
async def stream_paper_chat(paper_id: str, payload: ChatMessageRequest) -> StreamingResponse:
    """流式论文问答 SSE 接口。"""
    cfg = await resolve_endpoint_with_auto_local(
        "qa",
        provider_override=payload.provider_override,
        model_override=payload.model_override,
    )
    if cfg is None:
        raise HTTPException(
            status_code=400,
            detail="尚未配置可用 AI 模型。请在「设置 -> 接入」中配置 API Key 或启动本地 Ollama / LM Studio。",
        )

    personas = get_setting("personas", []) or []
    persona_obj = next((p for p in personas if p["id"] == payload.persona), None) or (personas[0] if personas else {"id": "standard", "system_prompt": "你是一位严谨的科研阅读助手。"})
    ctx_limit = await resolve_model_context_window(cfg)
    paper_budget = min(40000, max(11500, int(ctx_limit * 0.65)))

    paper_ctx, block_lookup = _build_paper_context(
        paper_id,
        selected_block_id=payload.selected_block_id,
        selected_page=payload.selected_page,
        char_budget=paper_budget,
    )

    now = utc_now_iso()
    session_id = payload.session_id
    ctx_serialized = json.dumps([it.model_dump() for it in payload.context_items], ensure_ascii=False)
    att_serialized = json.dumps(
        [
            {
                "name": a.name,
                "kind": a.kind,
                "mime_type": a.mime_type,
                "size": a.size,
                "image_data_url": a.image_data_url if a.kind == "image" else "",
                "text_content": (a.text_content or "")[:300],
            }
            for a in payload.attachments
        ],
        ensure_ascii=False,
    )

    with db_session() as conn:
        if not session_id:
            session_id = str(uuid.uuid4())[:12]
            short_title = payload.question.strip()[:28] or "新对话"
            conn.execute(
                "INSERT INTO chat_sessions (id, paper_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, paper_id, short_title, now, now),
            )
        else:
            conn.execute("UPDATE chat_sessions SET updated_at = ? WHERE id = ?", (now, session_id))

        user_msg_id = str(uuid.uuid4())[:12]
        conn.execute(
            """
            INSERT INTO chat_messages (id, session_id, paper_id, role, content, persona, image_data_url, context_items_json, attachments_json, created_at)
            VALUES (?, ?, ?, 'user', ?, ?, ?, ?, ?, ?)
            """,
            (user_msg_id, session_id, paper_id, payload.question, payload.persona, payload.image_data_url, ctx_serialized, att_serialized, now),
        )
        increment_career_counter(conn, "total_ai_questions_asked", 1)
        history_rows = conn.execute(
            "SELECT role, content FROM chat_messages WHERE session_id = ? ORDER BY created_at ASC",
            (session_id,),
        ).fetchall()

    rules_prefix = get_global_ai_rules_prefix()
    note_protocol = (
        "读写笔记协议：\n"
        "- 上下文末尾如包含「当前已有的本地阅读笔记」，你可直接阅读并结合其内容作答；\n"
        "- 仅当用户在提问中明确要求你将回答、公式、概念区分或总结“写入/记录/保存到笔记”时，除正常回复外，请在回答最后追加标签：\n"
        "  <paperlist_note_write mode=\"append\" title=\"笔记小节标题\">此处写要存入笔记的规范 Markdown（可用 $...$ / $$...$$ 公式、表格或简洁 ```svg 流程图）</paperlist_note_write>\n"
        "  普通问答若用户未要求写入笔记，不要输出该标签。\n\n"
    )
    system_prompt = (
        f"{rules_prefix}"
        f"{persona_obj['system_prompt']}\n\n"
        f"{note_protocol}"
        f"引用与格式规范：正文中每当提及或依据论文某一段内容时，务必紧跟一个引用标记 [[章节名 · p.页码 | block_id]]，"
        f"其中 block_id 必须原封不动抄自下方上下文方括号中的 `| block_id]`。数学公式请使用 `$...$` 或 `$$...$$`，对比数据优先使用标准 Markdown 表格。\n\n"
        f"{paper_ctx}"
    )

    api_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    # 根据模型上下文上限动态裁剪尽量多轮历史
    history_char_budget = max(8000, int(ctx_limit * 1.4) - len(system_prompt))
    selected_hist: list[dict[str, str]] = []
    acc_h = 0
    for h in reversed(history_rows[:-1]):
        c_str = h["content"] or ""
        if acc_h + len(c_str) > history_char_budget and selected_hist:
            break
        selected_hist.append({"role": h["role"], "content": c_str})
        acc_h += len(c_str)
    api_messages.extend(reversed(selected_hist))

    focus_prefix = ""
    context_imgs: list[str] = []
    if payload.context_items:
        focus_prefix += "用户当前圈选/引用的上下文批注卡片如下（请逐一精准结合这些批注与片段回答）：\n"
        for idx, item in enumerate(payload.context_items, start=1):
            p_str = f"第 {item.page_num} 页" if item.page_num else "当前页"
            b_str = f"block_id={item.block_id}" if item.block_id else "area"
            focus_prefix += f"[Comment {idx} · {p_str} · {b_str}]\n"
            if item.text:
                focus_prefix += f"原文内容：\n\"\"\"{item.text}\"\"\"\n"
            if item.comment:
                focus_prefix += f"用户批注：{item.comment}\n"
            if item.image_data_url:
                context_imgs.append(item.image_data_url)
                focus_prefix += "（附有框选区域视觉截图）\n"
            focus_prefix += "\n"

    if payload.attachments:
        focus_prefix += "用户随本轮提问上传了以下参考附件：\n"
        for att in payload.attachments:
            if att.kind == "image" and att.image_data_url:
                context_imgs.append(att.image_data_url)
                focus_prefix += f"- 图片附件：{att.name}\n"
            elif att.kind == "file":
                focus_prefix += f"- 文件附件《{att.name}》内容节选：\n```\n{(att.text_content or '')[:12000]}\n```\n"
        focus_prefix += "\n"

    if payload.selected_text:
        focus_prefix += f"用户当前选中的原文片段（位于第 {payload.selected_page or '?'} 页，block_id={payload.selected_block_id or 'unknown'}）：\n\"\"\"{payload.selected_text}\"\"\"\n\n"
    if payload.scope_note:
        focus_prefix += f"附加范围提示：{payload.scope_note}\n\n"
    if payload.image_data_url and payload.image_data_url not in context_imgs:
        context_imgs.insert(0, payload.image_data_url)

    user_text = f"{focus_prefix}用户提问：{payload.question}"
    if context_imgs and not cfg.get("is_local"):
        content_parts: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
        for img_url in context_imgs[:4]:
            content_parts.append({"type": "image_url", "image_url": {"url": img_url}})
        api_messages.append({"role": "user", "content": content_parts})
    else:
        if context_imgs and cfg.get("is_local"):
            user_text += "\n（注：用户同时框选或上传了图表/图片，请结合上述同页段落与图注内容重点作答。）"
        api_messages.append({"role": "user", "content": user_text})

    note_write_re = re.compile(
        r'<paperlist_note_write(?:\s+[^>]*)?title="([^"]*)"[^>]*>([\s\S]*?)</paperlist_note_write>',
        re.IGNORECASE,
    )

    async def sse_gen():
        full_content = ""
        full_reasoning = ""
        pt = 0
        ct = 0
        yield f"data: {json.dumps({'type': 'meta', 'session_id': session_id, 'model': cfg['model'], 'context_limit': ctx_limit}, ensure_ascii=False)}\n\n"
        try:
            async for ev in stream_chat_completion(cfg, api_messages, task_type="qa"):
                if ev["type"] == "reasoning":
                    full_reasoning += ev["text"]
                    yield f"data: {json.dumps({'type': 'reasoning', 'text': ev['text']}, ensure_ascii=False)}\n\n"
                elif ev["type"] == "delta":
                    full_content += ev["text"]
                    yield f"data: {json.dumps({'type': 'delta', 'text': ev['text']}, ensure_ascii=False)}\n\n"
                elif ev["type"] == "done":
                    pt = ev.get("prompt_tokens", 0)
                    ct = ev.get("completion_tokens", 0)

            note_updated = False
            note_title = ""
            clean_content = full_content
            nw_matches = list(note_write_re.finditer(clean_content))
            if nw_matches:
                with db_session() as conn:
                    for m in nw_matches:
                        title_str = m.group(1).strip() or "AI 对话记录"
                        body_str = m.group(2).strip()
                        if body_str:
                            _append_ai_section_to_markdown(conn, paper_id, title_str, body_str)
                            note_updated = True
                            note_title = title_str
                clean_content = note_write_re.sub(
                    lambda m: f"\n\n> ✅ 已自动写入阅读笔记：「{m.group(1).strip() or 'AI 对话记录'}」",
                    clean_content,
                ).strip()

            citations = _extract_citations(clean_content, block_lookup)
            asst_msg_id = str(uuid.uuid4())[:12]
            with db_session() as conn:
                conn.execute(
                    """
                    INSERT INTO chat_messages (id, session_id, paper_id, role, content, citations_json,
                                               reasoning_text, persona, model_used, prompt_tokens, completion_tokens, created_at)
                    VALUES (?, ?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        asst_msg_id,
                        session_id,
                        paper_id,
                        clean_content,
                        json.dumps(citations, ensure_ascii=False),
                        full_reasoning,
                        payload.persona,
                        cfg["model"],
                        pt,
                        ct,
                        utc_now_iso(),
                    ),
                )
            yield f"data: {json.dumps({'type': 'done', 'message_id': asst_msg_id, 'citations': citations, 'prompt_tokens': pt, 'completion_tokens': ct, 'model': cfg['model'], 'context_limit': ctx_limit, 'context_used_tokens': pt + ct, 'note_updated': note_updated, 'note_title': note_title}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(sse_gen(), media_type="text/event-stream")


@router.post("/ai/quick-ask")
async def quick_ask(payload: QuickAskRequest) -> dict[str, Any]:
    """⌘K 全局命令面板快速向 AI 提问接口（感知馆藏论文库与当前阅读论文）。"""
    cfg = await resolve_endpoint_with_auto_local(
        "qa",
        provider_override=payload.provider_override,
        model_override=payload.model_override,
    )
    if cfg is None:
        raise HTTPException(status_code=400, detail="尚未配置可用 AI 模型，请先在「设置 -> 接入」中配置密钥或启动本地 Ollama / LM Studio。")
    from ..services.llm_gateway import chat_completion

    # 汇总当前本地论文库目录，支持用户在主页推荐、检索与对比馆藏论文
    library_lines: list[str] = []
    with db_session() as conn:
        p_rows = conn.execute(
            """
            SELECT p.id, p.title, p.title_zh, p.authors, p.year, p.venue, p.read_status, p.abstract
            FROM papers p
            ORDER BY p.is_pinned DESC, coalesce(p.last_opened_at, p.created_at) DESC
            LIMIT 40
            """
        ).fetchall()
        for r in p_rows:
            tag_rows = conn.execute(
                "SELECT t.name FROM tags t JOIN paper_tags pt ON pt.tag_id = t.id WHERE pt.paper_id = ?",
                (r["id"],),
            ).fetchall()
            tag_str = ", ".join(t["name"] for t in tag_rows) if tag_rows else "无标签"
            try:
                auth_list = json.loads(r["authors"] or "[]")
                auth_str = ", ".join(auth_list[:3]) if isinstance(auth_list, list) else str(r["authors"])
            except Exception:
                auth_str = ""
            abs_preview = (r["abstract"] or "").strip().replace("\n", " ")[:200]
            library_lines.append(
                f"- 《{r['title']}》"
                + (f"（{r['title_zh']}）" if r["title_zh"] else "")
                + f" | {r['year'] or '未知年份'} · {r['venue'] or '未注明会议'} | 作者: {auth_str} | 标签: {tag_str} | 状态: {r['read_status']} | 摘要: {abs_preview}"
            )

    ctx_parts: list[str] = []
    if library_lines:
        ctx_parts.append("用户当前本地论文库馆藏目录：\n" + "\n".join(library_lines))
    if payload.paper_id:
        try:
            ctx_str, _ = _build_paper_context(payload.paper_id)
            ctx_parts.append(f"当前正在阅读的论文节选：\n{ctx_str[:4200]}")
        except Exception:
            pass

    rules_prefix = get_global_ai_rules_prefix()
    full_ctx = ("\n\n" + "\n\n".join(ctx_parts)) if ctx_parts else ""
    try:
        with db_session() as conn:
            increment_career_counter(conn, "total_ai_questions_asked", 1)
        res = await chat_completion(
            cfg,
            [
                {
                    "role": "system",
                    "content": f"{rules_prefix}你是 FloeScholar 桌面文献工作台的内置研究助手，请用简洁清晰的简体中文回答用户问题。若用户要求推荐文档库里的论文，请优先基于提供的「本地论文库馆藏目录」真实文献名称与内容作答，不要编造不存在的馆藏篇目。",
                },
                {"role": "user", "content": f"{payload.query}{full_ctx}"},
            ],
            task_type="qa",
            max_tokens=1200,
        )
        return {"answer": res["content"], "model": cfg["model"]}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"模型调用失败：{exc}") from exc
