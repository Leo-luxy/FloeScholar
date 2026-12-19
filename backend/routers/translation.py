"""全文/当前页优先句子级对齐翻译、目录翻译补全与三句话 AI 论文摘要路由。"""

from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..db import db_session
from ..models import TranslateRequest
from ..services.llm_gateway import chat_completion, resolve_endpoint_with_auto_local
from ..services.translator_service import (
    extract_paper_glossary,
    strip_json_fence,
    translate_sentence_batch,
    translate_table_cells,
)

router = APIRouter(prefix="/api", tags=["translation"])


async def _translate_sections_titles(cfg: dict[str, Any], paper_id: str, target_lang: str) -> None:
    with db_session() as conn:
        secs = conn.execute(
            "SELECT id, title_en FROM sections WHERE paper_id = ? AND (title_zh IS NULL OR title_zh = '')",
            (paper_id,),
        ).fetchall()
    if not secs:
        return
    items = [{"sid": s["id"], "en": s["title_en"]} for s in secs]
    for i in range(0, len(items), 25):
        chunk = items[i : i + 25]
        try:
            res = await translate_sentence_batch(cfg, chunk, {}, target_lang=target_lang)
            with db_session() as conn:
                for sid, zh in res.items():
                    conn.execute("UPDATE sections SET title_zh = ? WHERE id = ?", (zh, sid))
        except Exception:
            pass


@router.post("/papers/{paper_id}/translate")
async def translate_paper_stream(paper_id: str, payload: TranslateRequest) -> StreamingResponse:
    """流式执行全文或优先页的句子级对齐翻译，通过 SSE 推送实时进度与译文更新。"""
    with db_session() as conn:
        paper_row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper_row:
            raise HTTPException(status_code=404, detail="论文不存在")

    cfg = await resolve_endpoint_with_auto_local("translation")
    if cfg is None:
        raise HTTPException(
            status_code=400,
            detail="尚未配置可用 AI 模型。请在「设置 -> 接入」中填写 API Key 或启动本地 Ollama / LM Studio。",
        )

    async def event_stream():
        try:
            with db_session() as conn:
                p = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
                glossary: dict[str, str] = {}
                if p["glossary_json"]:
                    try:
                        glossary = json.loads(p["glossary_json"])
                    except Exception:
                        glossary = {}

                if not glossary:
                    glossary = await extract_paper_glossary(
                        cfg, p["title"], p["abstract"] or "", target_lang=payload.target_lang
                    )
                    conn.execute(
                        "UPDATE papers SET glossary_json = ?, target_lang = ?, translation_status = 'translating' WHERE id = ?",
                        (json.dumps(glossary, ensure_ascii=False), payload.target_lang, paper_id),
                    )
                else:
                    conn.execute(
                        "UPDATE papers SET target_lang = ?, translation_status = 'translating' WHERE id = ?",
                        (payload.target_lang, paper_id),
                    )

                if payload.force_retranslate:
                    conn.execute("UPDATE blocks SET text_zh = '' WHERE paper_id = ?", (paper_id,))
                    conn.execute("UPDATE sentences SET text_zh = '' WHERE paper_id = ?", (paper_id,))

                blk_rows = conn.execute(
                    """
                    SELECT * FROM blocks
                    WHERE paper_id = ? AND is_hidden = 0
                      AND block_type IN ('heading', 'paragraph', 'caption', 'footnote', 'table')
                    ORDER BY order_index ASC
                    """,
                    (paper_id,),
                ).fetchall()

            # 翻译目录标题
            await _translate_sections_titles(cfg, paper_id, payload.target_lang)

            # 过滤待翻译块（只要块内仍有任意一句 text_zh 为空即必须纳入补翻），优先把 priority_page 排在最前面
            pending_blocks = []
            already_done = 0
            total_count = len(blk_rows)
            with db_session() as conn:
                for b in blk_rows:
                    has_untranslated_sent = False
                    if b["block_type"] != "table":
                        untrans_cnt = conn.execute(
                            """
                            SELECT COUNT(*) FROM sentences
                            WHERE block_id = ? AND length(trim(text_en)) > 2 AND trim(coalesce(text_zh, '')) = ''
                            """,
                            (b["id"],),
                        ).fetchone()[0]
                        has_untranslated_sent = untrans_cnt > 0

                    is_done_block = bool((b["text_zh"] or "").strip()) and not has_untranslated_sent
                    if b["block_type"] == "table" and b["table_json"]:
                        t_data = json.loads(b["table_json"])
                        is_done_block = t_data.get("rows_zh") != t_data.get("rows_en")

                    if payload.block_ids and b["id"] not in payload.block_ids:
                        if is_done_block:
                            already_done += 1
                        continue

                    needs = payload.force_retranslate or not is_done_block
                    if needs:
                        b_dict = dict(b)
                        b_dict["_force"] = bool(payload.force_retranslate)
                        pending_blocks.append(b_dict)
                    else:
                        already_done += 1

            if payload.priority_page:
                pending_blocks.sort(
                    key=lambda x: (0 if x["page_num"] == payload.priority_page else 1, abs(x["page_num"] - payload.priority_page), x["order_index"])
                )

            yield f"data: {json.dumps({'type': 'start', 'total': total_count, 'done': already_done, 'model': cfg['model']}, ensure_ascii=False)}\n\n"

            done_count = already_done
            prev_context = ""

            # 分批处理：小批量（每 2 块或 900 字）精确对齐，防止模型长 JSON 输出遗漏句末译文
            text_queue: list[dict[str, Any]] = []
            for blk in pending_blocks:
                if blk["block_type"] == "table" and blk["table_json"]:
                    t_data = json.loads(blk["table_json"])
                    rows_zh = await translate_table_cells(cfg, t_data["rows_en"], glossary, target_lang=payload.target_lang)
                    t_data["rows_zh"] = rows_zh
                    summary_zh = " | ".join(c for r in rows_zh[:2] for c in r if c)[:160]
                    with db_session() as conn:
                        conn.execute(
                            "UPDATE blocks SET table_json = ?, text_zh = ? WHERE id = ?",
                            (json.dumps(t_data, ensure_ascii=False), summary_zh, blk["id"]),
                        )
                    done_count += 1
                    yield f"data: {json.dumps({'type': 'block', 'block_id': blk['id'], 'table_json': t_data, 'done': done_count, 'total': total_count}, ensure_ascii=False)}\n\n"
                    continue

                text_queue.append(blk)
                char_sum = sum(len(x["text_en"] or "") for x in text_queue)
                if len(text_queue) >= 2 or char_sum >= 900:
                    async for ev in _flush_text_batch(cfg, text_queue, glossary, prev_context, payload.target_lang, done_count, total_count):
                        if ev["type"] == "progress":
                            done_count = ev["done"]
                            prev_context = ev.pop("last_ctx", prev_context)
                        yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    text_queue = []

            if text_queue:
                async for ev in _flush_text_batch(cfg, text_queue, glossary, prev_context, payload.target_lang, done_count, total_count):
                    if ev["type"] == "progress":
                        done_count = ev["done"]
                        prev_context = ev.pop("last_ctx", prev_context)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

            with db_session() as conn:
                # 若本次只是一页局部补翻，依据真实全篇已完块数决定 translation_status 是 partial 还是 done
                real_done = conn.execute(
                    """
                    SELECT COUNT(*) FROM blocks b
                    WHERE b.paper_id = ? AND b.is_hidden = 0
                      AND b.block_type IN ('heading', 'paragraph', 'caption', 'footnote', 'table')
                      AND trim(coalesce(b.text_zh, '')) != ''
                      AND NOT EXISTS (
                        SELECT 1 FROM sentences s
                        WHERE s.block_id = b.id AND length(trim(s.text_en)) > 2 AND trim(coalesce(s.text_zh, '')) = ''
                      )
                    """,
                    (paper_id,),
                ).fetchone()[0]
                final_status = "done" if real_done >= total_count and total_count > 0 else "partial"
                conn.execute(
                    "UPDATE papers SET translation_status = ?, translated_blocks = ?, total_translatable_blocks = ? WHERE id = ?",
                    (final_status, real_done, total_count, paper_id),
                )
            yield f"data: {json.dumps({'type': 'done', 'done': real_done, 'total': total_count}, ensure_ascii=False)}\n\n"
        except Exception as exc:
            with db_session() as conn:
                conn.execute("UPDATE papers SET translation_status = 'partial' WHERE id = ?", (paper_id,))
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


async def _flush_text_batch(
    cfg: dict[str, Any],
    batch_blocks: list[dict[str, Any]],
    glossary: dict[str, str],
    prev_context: str,
    target_lang: str,
    done_count: int,
    total_count: int,
):
    sent_items: list[dict[str, str]] = []
    block_sentence_ids: dict[str, list[str]] = {}
    with db_session() as conn:
        for blk in batch_blocks:
            force_b = bool(blk.get("_force"))
            s_rows = conn.execute(
                "SELECT id, text_en, text_zh FROM sentences WHERE block_id = ? ORDER BY sent_index ASC",
                (blk["id"],),
            ).fetchall()
            if s_rows:
                ids = []
                for sr in s_rows:
                    if force_b or not (sr["text_zh"] or "").strip():
                        sent_items.append({"sid": sr["id"], "en": sr["text_en"]})
                    ids.append(sr["id"])
                block_sentence_ids[blk["id"]] = ids
            elif (blk["text_en"] or "").strip():
                sid = f"{blk['id']}_whole"
                sent_items.append({"sid": sid, "en": blk["text_en"]})
                block_sentence_ids[blk["id"]] = [sid]

    translated_map = await translate_sentence_batch(
        cfg, sent_items, glossary, prev_context=prev_context, target_lang=target_lang
    )

    updated_blocks: list[dict[str, Any]] = []
    with db_session() as conn:
        for blk in batch_blocks:
            sids = block_sentence_ids.get(blk["id"], [])
            for sid in sids:
                zh = translated_map.get(sid, "").strip()
                if zh and not sid.endswith("_whole"):
                    conn.execute("UPDATE sentences SET text_zh = ? WHERE id = ?", (zh, sid))

            # 从数据库重读完整句子列表，确保保留已译句子 + 合并新补翻句子，生成完整块级译文
            all_s_rows = conn.execute(
                "SELECT id, text_zh FROM sentences WHERE block_id = ? ORDER BY sent_index ASC",
                (blk["id"],),
            ).fetchall()
            if all_s_rows:
                zh_parts = [(r["text_zh"] or "").strip() for r in all_s_rows if (r["text_zh"] or "").strip()]
                sent_updates = [{"id": r["id"], "text_zh": (r["text_zh"] or "").strip()} for r in all_s_rows]
                full_zh = " ".join(zh_parts).strip()
            else:
                whole_zh = translated_map.get(f"{blk['id']}_whole", "").strip()
                full_zh = whole_zh or (blk.get("text_zh") or "").strip()
                sent_updates = []

            if full_zh:
                conn.execute("UPDATE blocks SET text_zh = ? WHERE id = ?", (full_zh, blk["id"]))
                if blk["block_type"] == "heading":
                    conn.execute("UPDATE sections SET title_zh = ? WHERE block_id = ?", (full_zh, blk["id"]))
            done_count += 1
            updated_blocks.append(
                {
                    "block_id": blk["id"],
                    "text_zh": full_zh,
                    "sentences": sent_updates,
                }
            )
        # 更新进度计数
        conn.execute(
            "UPDATE papers SET translated_blocks = ? WHERE id = ?",
            (done_count, batch_blocks[0]["paper_id"]),
        )

    last_ctx = " ".join(it["en"] for it in sent_items[-2:]) if sent_items else prev_context
    yield {
        "type": "progress",
        "done": done_count,
        "total": total_count,
        "blocks": updated_blocks,
        "last_ctx": last_ctx,
    }


@router.post("/papers/{paper_id}/summary")
async def generate_three_sentence_summary(paper_id: str) -> dict[str, Any]:
    """生成 ReadArc 同款「三句话论文摘要」（核心贡献 / 方法架构 / 代价与局限）。"""
    cfg = await resolve_endpoint_with_auto_local("summary")
    if cfg is None:
        raise HTTPException(status_code=400, detail="尚未配置可用 AI 模型，请先在「设置 -> 接入」配置模型")

    with db_session() as conn:
        paper = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper:
            raise HTTPException(status_code=404, detail="论文不存在")
        blocks = conn.execute(
            "SELECT page_num, block_type, text_en FROM blocks WHERE paper_id = ? AND is_hidden = 0 AND block_type IN ('heading','paragraph') ORDER BY order_index ASC LIMIT 45",
            (paper_id,),
        ).fetchall()

    context_text = "\n".join(f"[p.{b['page_num']}] {b['text_en']}" for b in blocks)[:9000]
    prompt = (
        "请阅读以下论文节选，生成严格三句话的中文论文速览摘要，帮助科研人员 10 秒钟决定是否精读：\n"
        "- 第 1 句（核心定位与问题）：用一句话讲清提出了什么核心方法/架构，解决什么任务与痛点；\n"
        "- 第 2 句（核心机制与关键实证结果）：讲清核心技术设计及原文报道的关键定量结果；\n"
        "- 第 3 句（代价、假设与边界局限）：客观指出计算/显存代价、前提假设或尚未验证的适用边界。\n"
        '只输出严格 JSON：{"sentences": ["第一句...", "第二句...", "第三句..."]}\n\n'
        f"论文标题：{paper['title']}\n摘要：{paper['abstract']}\n正文节选：\n{context_text}"
    )

    res = await chat_completion(
        cfg,
        [{"role": "user", "content": prompt}],
        task_type="summary",
        temperature=0.2,
        max_tokens=800,
        response_json=True,
    )
    sentences: list[str] = []
    try:
        parsed = json.loads(strip_json_fence(res["content"]))
        raw_s = parsed.get("sentences") or []
        sentences = [str(s).strip() for s in raw_s if str(s).strip()][:3]
    except Exception:
        lines = [ln.strip("-•0123. ") for ln in res["content"].splitlines() if ln.strip()]
        sentences = lines[:3]

    summary_obj = {"sentences": sentences, "model": cfg["model"]}
    with db_session() as conn:
        conn.execute(
            "UPDATE papers SET summary_json = ? WHERE id = ?",
            (json.dumps(summary_obj, ensure_ascii=False), paper_id),
        )
    return {"summary": summary_obj}


@router.post("/translate-snippet")
async def translate_snippet(payload: dict[str, Any]) -> dict[str, Any]:
    """行间划词快捷翻译单段或单句。"""
    text = str(payload.get("text") or "").strip()
    target_lang = str(payload.get("target_lang") or "zh")
    if not text:
        raise HTTPException(status_code=400, detail="待翻译文本为空")
    cfg = await resolve_endpoint_with_auto_local("translation")
    if cfg is None:
        raise HTTPException(status_code=400, detail="未配置 AI 模型")
    res = await translate_sentence_batch(cfg, [{"sid": "snip", "en": text}], {}, target_lang=target_lang)
    return {"translation": res.get("snip", ""), "model": cfg["model"]}
