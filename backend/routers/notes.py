"""高亮批注、AI 生成阅读笔记与本地 Markdown 文件双向实时同步路由。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from ..db import db_session, increment_career_counter, utc_now_iso
from ..models import HighlightCreate, HighlightUpdate, NoteAppendRequest, NotesContentUpdate
from ..services.llm_gateway import chat_completion, get_global_ai_rules_prefix, resolve_endpoint_with_auto_local

router = APIRouter(prefix="/api", tags=["notes"])


def _sync_highlights_to_markdown(conn: Any, paper_id: str) -> str:
    """将自动高亮摘录区块同步更新到磁盘上的本地 Markdown 文件，同时保留用户手写部分。"""
    paper = conn.execute("SELECT title, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
    if not paper or not paper["note_md_path"]:
        return ""
    md_path = Path(paper["note_md_path"])
    existing = md_path.read_text(encoding="utf-8", errors="ignore") if md_path.exists() else f"# {paper['title']}\n\n"

    hl_rows = conn.execute(
        "SELECT page_num, selected_text, color, note_text, created_at FROM highlights WHERE paper_id = ? ORDER BY page_num ASC, created_at ASC",
        (paper_id,),
    ).fetchall()

    start_marker = "<!-- PAPERLIST_HIGHLIGHTS_START -->"
    end_marker = "<!-- PAPERLIST_HIGHLIGHTS_END -->"

    hl_lines = [start_marker, "## 高亮与批注摘录", ""]
    if not hl_rows:
        hl_lines.append("_暂无高亮摘录_")
    else:
        for h in hl_rows:
            hl_lines.append(f"- **[p.{h['page_num']}]** {h['selected_text']}")
            if h["note_text"]:
                hl_lines.append(f"  - 批注：{h['note_text']}")
    hl_lines.append(end_marker)
    block_text = "\n".join(hl_lines)

    if start_marker in existing and end_marker in existing:
        pre = existing.split(start_marker)[0].rstrip()
        post = existing.split(end_marker)[1].lstrip()
        new_content = f"{pre}\n\n{block_text}\n\n{post}".rstrip() + "\n"
    else:
        new_content = f"{existing.rstrip()}\n\n{block_text}\n"

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(new_content, encoding="utf-8")
    return new_content


def _parse_chat_note_entries(inner: str) -> list[dict[str, str]]:
    """从对话沉淀区中解析按次记录的分块条目，同时兼容带标记的新分块与历史 ### 标题分块。"""
    body = re.sub(r"^##\s+对话沉淀与概念辨析\s*\n*", "", inner.strip()).strip()
    if not body:
        return []

    entries: list[dict[str, str]] = []
    # 先匹配显式分块标记 <!-- PAPERLIST_NOTE_ENTRY:{id}:{ts} --> ... <!-- /PAPERLIST_NOTE_ENTRY:{id} -->
    explicit_pat = re.compile(
        r"<!--\s*PAPERLIST_NOTE_ENTRY:([A-Za-z0-9_-]+):([^>\s]*)\s*-->\s*([\s\S]*?)<!--\s*/PAPERLIST_NOTE_ENTRY:\1\s*-->"
    )
    pos = 0
    legacy_idx = 0

    def _split_legacy_chunk(chunk_text: str) -> None:
        nonlocal legacy_idx
        chunk_text = chunk_text.strip()
        if not chunk_text:
            return
        parts = re.split(r"(?m)^(?=###\s+)", chunk_text)
        for p in parts:
            p = p.strip()
            if not p:
                continue
            m_h = re.match(r"^###\s+([^\n]+)\n*([\s\S]*)$", p)
            if m_h:
                t = m_h.group(1).strip()
                c = m_h.group(2).strip()
            else:
                t = "补充笔记"
                c = p
            h6 = hashlib.sha1(p.encode("utf-8", errors="ignore")).hexdigest()[:6]
            entries.append({
                "id": f"legacy_{legacy_idx}_{h6}",
                "title": t,
                "content": c,
                "created_at": "",
            })
            legacy_idx += 1

    for m in explicit_pat.finditer(body):
        if m.start() > pos:
            _split_legacy_chunk(body[pos:m.start()])
        eid = m.group(1).strip()
        ts = m.group(2).strip()
        inner_blk = m.group(3).strip()
        m_h = re.match(r"^###\s+([^\n]+)\n*([\s\S]*)$", inner_blk)
        if m_h:
            t = m_h.group(1).strip()
            c = m_h.group(2).strip()
        else:
            t = "笔记"
            c = inner_blk
        entries.append({"id": eid, "title": t, "content": c, "created_at": ts})
        pos = m.end()

    if pos < len(body):
        _split_legacy_chunk(body[pos:])

    return entries


def _rebuild_chat_notes_block(entries: list[dict[str, str]]) -> str:
    if not entries:
        return ""
    lines = ["<!-- PAPERLIST_AI_CHAT_NOTES_START -->", "## 对话沉淀与概念辨析", ""]
    for ent in entries:
        eid = ent["id"]
        ts = ent.get("created_at") or utc_now_iso()
        lines.append(f"<!-- PAPERLIST_NOTE_ENTRY:{eid}:{ts} -->")
        lines.append(f"### {ent['title'].strip()}")
        lines.append("")
        lines.append(ent["content"].strip())
        lines.append(f"<!-- /PAPERLIST_NOTE_ENTRY:{eid} -->")
        lines.append("")
    lines.append("<!-- PAPERLIST_AI_CHAT_NOTES_END -->")
    return "\n".join(lines)


def _parse_note_blocks(md_content: str) -> dict[str, Any]:
    """拆分 AI 精读总结、按次追加笔记条目与手写自由笔记，供前端分块展示与按块删除。"""
    ai_m = re.search(r"<!-- PAPERLIST_AI_NOTES_START -->([\s\S]*?)<!-- PAPERLIST_AI_NOTES_END -->", md_content)
    ai_summary_note = ""
    if ai_m:
        ai_summary_note = re.sub(r"^##\s+AI\s*·\s*阅读笔记\s*", "", ai_m.group(1).strip()).strip()

    chat_m = re.search(
        r"<!-- PAPERLIST_AI_CHAT_NOTES_START -->([\s\S]*?)<!-- PAPERLIST_AI_CHAT_NOTES_END -->", md_content
    )
    note_entries = _parse_chat_note_entries(chat_m.group(1)) if chat_m else []

    free = md_content
    for pat in (
        r"<!-- PAPERLIST_HIGHLIGHTS_START -->[\s\S]*?<!-- PAPERLIST_HIGHLIGHTS_END -->",
        r"<!-- PAPERLIST_AI_NOTES_START -->[\s\S]*?<!-- PAPERLIST_AI_NOTES_END -->",
        r"<!-- PAPERLIST_AI_CHAT_NOTES_START -->[\s\S]*?<!-- PAPERLIST_AI_CHAT_NOTES_END -->",
    ):
        free = re.sub(pat, "", free)
    # 去掉初始模板首行标题与副标题提示行
    free = re.sub(r"^\s*#\s+[^\n]*\n?", "", free, count=1)
    free = re.sub(r"^\s*>\s*本地文献笔记\s*·\s*(?:FloeScholar|PaperList)\s*\n?", "", free, flags=re.MULTILINE)
    free_notes = free.strip()

    return {
        "ai_summary_note": ai_summary_note,
        "note_entries": note_entries,
        "free_notes": free_notes,
    }


@router.get("/papers/{paper_id}/notes")
def get_notes_and_highlights(paper_id: str) -> dict[str, Any]:
    with db_session() as conn:
        paper = conn.execute("SELECT title, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper:
            raise HTTPException(status_code=404, detail="论文不存在")
        hl_rows = conn.execute(
            "SELECT * FROM highlights WHERE paper_id = ? ORDER BY page_num ASC, created_at ASC", (paper_id,)
        ).fetchall()
        highlights = []
        for h in hl_rows:
            try:
                rects = json.loads(h["rects_json"])
            except Exception:
                rects = []
            highlights.append(
                {
                    "id": h["id"],
                    "paper_id": h["paper_id"],
                    "block_id": h["block_id"] or "",
                    "sentence_id": h["sentence_id"] or "",
                    "page_num": h["page_num"],
                    "rects": rects,
                    "selected_text": h["selected_text"],
                    "color": h["color"],
                    "note_text": h["note_text"] or "",
                    "created_at": h["created_at"],
                }
            )
        md_path = Path(paper["note_md_path"]) if paper["note_md_path"] else None
        md_content = md_path.read_text(encoding="utf-8", errors="ignore") if (md_path and md_path.exists()) else ""
        parsed = _parse_note_blocks(md_content)
        return {
            "note_md_path": str(md_path) if md_path else "",
            "note_md_filename": md_path.name if md_path else "notes.md",
            "markdown_content": md_content,
            "highlights": highlights,
            **parsed,
        }


@router.put("/papers/{paper_id}/notes")
def save_markdown_notes(paper_id: str, payload: NotesContentUpdate) -> dict[str, Any]:
    with db_session() as conn:
        paper = conn.execute("SELECT note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper:
            raise HTTPException(status_code=404, detail="论文不存在")
        md_path = Path(paper["note_md_path"])
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(payload.content, encoding="utf-8")
    return {"ok": True, "note_md_path": str(md_path)}


@router.post("/papers/{paper_id}/highlights")
def create_highlight(paper_id: str, payload: HighlightCreate) -> dict[str, Any]:
    hid = str(uuid.uuid4())[:12]
    now = utc_now_iso()
    with db_session() as conn:
        if not conn.execute("SELECT id FROM papers WHERE id = ?", (paper_id,)).fetchone():
            raise HTTPException(status_code=404, detail="论文不存在")
        conn.execute(
            """
            INSERT INTO highlights (id, paper_id, block_id, sentence_id, page_num, rects_json, selected_text, color, note_text, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                hid,
                paper_id,
                payload.block_id,
                payload.sentence_id,
                payload.page_num,
                json.dumps(payload.rects),
                payload.selected_text,
                payload.color,
                payload.note_text,
                now,
            ),
        )
        increment_career_counter(conn, "total_highlights_created", 1)
        md_content = _sync_highlights_to_markdown(conn, paper_id)
        return {
            "highlight": {
                "id": hid,
                "paper_id": paper_id,
                "block_id": payload.block_id,
                "sentence_id": payload.sentence_id,
                "page_num": payload.page_num,
                "rects": payload.rects,
                "selected_text": payload.selected_text,
                "color": payload.color,
                "note_text": payload.note_text,
                "created_at": now,
            },
            "markdown_content": md_content,
        }


@router.patch("/highlights/{highlight_id}")
def update_highlight(highlight_id: str, payload: HighlightUpdate) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM highlights WHERE id = ?", (highlight_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="高亮不存在")
        new_color = payload.color if payload.color is not None else row["color"]
        new_note = payload.note_text if payload.note_text is not None else row["note_text"]
        conn.execute(
            "UPDATE highlights SET color = ?, note_text = ? WHERE id = ?",
            (new_color, new_note, highlight_id),
        )
        md_content = _sync_highlights_to_markdown(conn, row["paper_id"])
    return {"ok": True, "markdown_content": md_content}


@router.delete("/highlights/{highlight_id}")
def delete_highlight(highlight_id: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT paper_id FROM highlights WHERE id = ?", (highlight_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="高亮不存在")
        paper_id = row["paper_id"]
        conn.execute("DELETE FROM highlights WHERE id = ?", (highlight_id,))
        md_content = _sync_highlights_to_markdown(conn, paper_id)
    return {"ok": True, "deleted_highlight_id": highlight_id, "markdown_content": md_content}


def _append_ai_section_to_markdown(conn: Any, paper_id: str, title: str, content: str) -> str:
    """将对话中的重要概念解析/结论按独立可删除分块非破坏性追加至论文 Markdown 笔记文件。"""
    paper = conn.execute("SELECT title, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
    if not paper or not paper["note_md_path"]:
        return ""
    md_path = Path(paper["note_md_path"])
    existing = md_path.read_text(encoding="utf-8", errors="ignore") if md_path.exists() else f"# {paper['title']}\n\n"
    start_m = "<!-- PAPERLIST_AI_CHAT_NOTES_START -->"
    end_m = "<!-- PAPERLIST_AI_CHAT_NOTES_END -->"

    entry_id = uuid.uuid4().hex[:8]
    ts = utc_now_iso()
    entry_block = (
        f"<!-- PAPERLIST_NOTE_ENTRY:{entry_id}:{ts} -->\n"
        f"### {title.strip()}\n\n"
        f"{content.strip()}\n"
        f"<!-- /PAPERLIST_NOTE_ENTRY:{entry_id} -->"
    )

    if start_m in existing and end_m in existing:
        pre = existing.split(start_m)[0].rstrip()
        inner = existing.split(start_m)[1].split(end_m)[0].strip()
        post = existing.split(end_m)[1].lstrip()
        new_inner = f"{inner}\n\n{entry_block}" if inner else f"## 对话沉淀与概念辨析\n\n{entry_block}"
        updated_md = f"{pre}\n\n{start_m}\n{new_inner}\n{end_m}\n\n{post}".rstrip() + "\n"
    else:
        section_text = f"{start_m}\n## 对话沉淀与概念辨析\n\n{entry_block}\n{end_m}"
        updated_md = f"{existing.rstrip()}\n\n{section_text}\n"

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(updated_md, encoding="utf-8")
    return updated_md


@router.post("/papers/{paper_id}/notes/append")
def append_note_section(paper_id: str, payload: NoteAppendRequest) -> dict[str, Any]:
    with db_session() as conn:
        if not conn.execute("SELECT id FROM papers WHERE id = ?", (paper_id,)).fetchone():
            raise HTTPException(status_code=404, detail="论文不存在")
        updated = _append_ai_section_to_markdown(conn, paper_id, payload.title, payload.content)
    parsed = _parse_note_blocks(updated)
    return {"ok": True, "markdown_content": updated, **parsed}


@router.delete("/papers/{paper_id}/notes/entries/{entry_id}")
def delete_note_entry(paper_id: str, entry_id: str) -> dict[str, Any]:
    """按次精确删除单条追加笔记分块或 AI 精读总结块，不影响其他分块与高亮。"""
    with db_session() as conn:
        paper = conn.execute("SELECT title, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper:
            raise HTTPException(status_code=404, detail="论文不存在")
        md_path = Path(paper["note_md_path"]) if paper["note_md_path"] else None
        if not md_path or not md_path.exists():
            raise HTTPException(status_code=404, detail="笔记文件不存在")
        existing = md_path.read_text(encoding="utf-8", errors="ignore")

        if entry_id == "__ai_summary__":
            start_ai = "<!-- PAPERLIST_AI_NOTES_START -->"
            end_ai = "<!-- PAPERLIST_AI_NOTES_END -->"
            if start_ai not in existing or end_ai not in existing:
                raise HTTPException(status_code=404, detail="AI 阅读笔记块不存在")
            pre = existing.split(start_ai)[0].rstrip()
            post = existing.split(end_ai)[1].lstrip()
            updated_md = (f"{pre}\n\n{post}" if post else f"{pre}\n").rstrip() + "\n"
        else:
            start_m = "<!-- PAPERLIST_AI_CHAT_NOTES_START -->"
            end_m = "<!-- PAPERLIST_AI_CHAT_NOTES_END -->"
            if start_m not in existing or end_m not in existing:
                raise HTTPException(status_code=404, detail="笔记分块不存在")
            pre = existing.split(start_m)[0].rstrip()
            inner = existing.split(start_m)[1].split(end_m)[0]
            post = existing.split(end_m)[1].lstrip()
            entries = _parse_chat_note_entries(inner)
            remaining = [e for e in entries if e["id"] != entry_id]
            if len(remaining) == len(entries):
                raise HTTPException(status_code=404, detail="未找到指定笔记分块")
            rebuilt = _rebuild_chat_notes_block(remaining)
            parts = [p for p in (pre, rebuilt, post) if p.strip()]
            updated_md = "\n\n".join(parts).rstrip() + "\n"

        md_path.write_text(updated_md, encoding="utf-8")
        parsed = _parse_note_blocks(updated_md)
        return {"ok": True, "deleted_entry_id": entry_id, "markdown_content": updated_md, **parsed}


@router.post("/papers/{paper_id}/notes/generate-ai")
async def generate_ai_reading_notes(paper_id: str) -> dict[str, Any]:
    """一键由 AI 生成富媒体结构化阅读笔记（含公式、对比表、文章关键原图与自绘 SVG 架构图），零临时文件残留。"""
    cfg = await resolve_endpoint_with_auto_local("summary")
    if cfg is None:
        raise HTTPException(status_code=400, detail="尚未配置可用 AI 模型")

    with db_session() as conn:
        paper = conn.execute("SELECT title, abstract, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not paper:
            raise HTTPException(status_code=404, detail="论文不存在")
        blocks = conn.execute(
            "SELECT page_num, block_type, text_en, image_path FROM blocks WHERE paper_id = ? AND is_hidden = 0 AND block_type IN ('heading','paragraph','caption','figure') ORDER BY order_index ASC LIMIT 70",
            (paper_id,),
        ).fetchall()

    fig_lines: list[str] = []
    text_lines: list[str] = []
    for idx, b in enumerate(blocks):
        if b["block_type"] == "figure" and b["image_path"]:
            img_name = Path(b["image_path"]).name
            img_url = f"/api/papers/{paper_id}/figures/{img_name}"
            # 找相邻 caption
            cap = ""
            if idx + 1 < len(blocks) and blocks[idx + 1]["block_type"] == "caption":
                cap = blocks[idx + 1]["text_en"] or ""
            fig_lines.append(f"- 第 {b['page_num']} 页插图 URL: `{img_url}` | 图注: {cap[:160]}")
        elif b["text_en"]:
            text_lines.append(f"[p.{b['page_num']}] {b['text_en']}")

    ctx = "\n".join(text_lines)[:9000]
    fig_hint = (
        "以下是本文已提取出的原版关键插图资产，请在介绍方法架构或核心实验结果时直接使用 Markdown 图片语法嵌入 1~2 张最关键的原图：\n"
        + "\n".join(fig_lines[:6])
        + "\n\n"
        if fig_lines
        else ""
    )
    rules_prefix = get_global_ai_rules_prefix()
    prompt = (
        f"{rules_prefix}"
        "请直接输出一份结构清晰、可富媒体渲染的 Markdown 科研精读笔记（避免冗长前置思考，直击核心结论），包含：\n"
        "1. **Core Problem（核心问题）**\n"
        "2. **Method & Key Equations（方法拆解与核心公式）**：核心公式必须使用 `$...$` 或 `$$...$$` LaTeX 语法编写；如有论文原图可顺手嵌入 ![图注](URL)。\n"
        "3. **Architecture / Mechanism Visual Summary（核心结构 SVG 矢量示意图）**：在 ```svg 代码块内绘制一张简洁矢量图（`<svg viewBox=\"0 0 680 240\" xmlns=\"http://www.w3.org/2000/svg\">`，8~15 个圆角矩形与箭头即可，确保深浅背景高对比度），不要生成外部脚本。\n"
        "4. **Key Results & Comparison（核心结果与对比表格）**：用标准 Markdown 表格列出关键定量对比。\n"
        "5. **Scope & Limitations（适用边界与局限）**\n\n"
        f"{fig_hint}"
        f"论文标题：{paper['title']}\n摘要：{paper['abstract']}\n正文内容：\n{ctx}"
    )

    res = await chat_completion(
        cfg,
        [{"role": "user", "content": prompt}],
        task_type="summary",
        temperature=0.25,
        max_tokens=6000,
    )
    ai_md = (res.get("content") or "").strip()

    # 若推理模型耗尽首次输出预算导致 content 为空，则以精简提示词+更大预算自动重试一次，绝不清空原有笔记
    if not ai_md:
        retry_prompt = (
            f"{rules_prefix}"
            "请简明扼要、直接输出论文精读 Markdown 笔记（无需额外推导，直接给最终结构化笔记），包含：\n"
            "1. Core Problem；2. Method & Key Equations（含 LaTeX 公式，可嵌入原图）；"
            "3. 一个简洁 ```svg 流程图（`<svg viewBox=\"0 0 680 220\" xmlns=\"http://www.w3.org/2000/svg\">`，不超过 12 个元素）；"
            "4. Key Results（Markdown 表格）；5. Scope & Limitations。\n\n"
            f"{fig_hint}"
            f"论文标题：{paper['title']}\n摘要：{paper['abstract']}\n核心正文摘录：\n{ctx[:5000]}"
        )
        res_retry = await chat_completion(
            cfg,
            [{"role": "user", "content": retry_prompt}],
            task_type="summary",
            temperature=0.2,
            max_tokens=8192,
        )
        ai_md = (res_retry.get("content") or "").strip()

    if not ai_md:
        raise HTTPException(
            status_code=502,
            detail="AI 生成笔记内容为空（可能因推理过程耗尽输出额度），已保留原有笔记，请重试或更换摘要模型",
        )

    # 规范化模型偶发输出的 //api/ 协议相对链接及 /assets/ 路径，避免本地加载失败
    ai_md = re.sub(r"\]\(\s*(?:https?:)?//api/", "](/api/", ai_md, flags=re.IGNORECASE)
    ai_md = re.sub(r"\]\(\s*/api/papers/([^/]+)/assets/", r"](/api/papers/\1/figures/", ai_md, flags=re.IGNORECASE)

    md_path = Path(paper["note_md_path"])
    existing = md_path.read_text(encoding="utf-8", errors="ignore") if md_path.exists() else f"# {paper['title']}\n\n"
    start_m = "<!-- PAPERLIST_AI_NOTES_START -->"
    end_m = "<!-- PAPERLIST_AI_NOTES_END -->"
    section_text = f"{start_m}\n## AI · 阅读笔记\n\n{ai_md}\n{end_m}"

    if start_m in existing and end_m in existing:
        pre = existing.split(start_m)[0].rstrip()
        post = existing.split(end_m)[1].lstrip()
        updated_md = f"{pre}\n\n{section_text}\n\n{post}".rstrip() + "\n"
    else:
        updated_md = f"{existing.rstrip()}\n\n{section_text}\n"

    md_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.write_text(updated_md, encoding="utf-8")
    return {"ai_note": ai_md, "markdown_content": updated_md, "model": cfg["model"]}
