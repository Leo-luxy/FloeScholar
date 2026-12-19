"""阅读器数据接口：段落/句子坐标、PDF 文件流、插图文件流、轻编辑模式与恢复。"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..config import get_paper_asset_dir
from ..db import calibrate_paper_translation_progress, db_session, utc_now_iso
from ..models import BlockEditRequest, BlockInsertRequest, BlockMergeRequest
from ..services.sentence_splitter import split_plain_text_into_sentences
from .library import _hydrate_paper_row

router = APIRouter(prefix="/api", tags=["reader"])


@router.get("/papers/{paper_id}")
def get_paper_detail(paper_id: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="论文不存在")

        # 按需校准当前打开论文的翻译块统计，并记录最近打开时间
        calibrate_paper_translation_progress(conn, paper_id)
        conn.execute("UPDATE papers SET last_opened_at = ? WHERE id = ?", (utc_now_iso(), paper_id))
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        paper = _hydrate_paper_row(conn, row)

        sec_rows = conn.execute(
            "SELECT * FROM sections WHERE paper_id = ? ORDER BY order_index ASC", (paper_id,)
        ).fetchall()
        sections = [
            {
                "id": s["id"],
                "level": s["level"],
                "number_label": s["number_label"] or "",
                "title_en": s["title_en"],
                "title_zh": s["title_zh"] or "",
                "page_num": s["page_num"],
                "block_id": s["block_id"],
                "order_index": s["order_index"],
            }
            for s in sec_rows
        ]

        blk_rows = conn.execute(
            "SELECT * FROM blocks WHERE paper_id = ? ORDER BY order_index ASC", (paper_id,)
        ).fetchall()
        sent_rows = conn.execute(
            "SELECT * FROM sentences WHERE paper_id = ? ORDER BY sent_index ASC", (paper_id,)
        ).fetchall()

        sents_by_block: dict[str, list[dict[str, Any]]] = {}
        all_sentences: list[dict[str, Any]] = []
        for sr in sent_rows:
            try:
                rects = json.loads(sr["rects_json"])
            except Exception:
                rects = []
            s_obj = {
                "id": sr["id"],
                "block_id": sr["block_id"],
                "sent_index": sr["sent_index"],
                "text_en": sr["text_en"],
                "text_zh": sr["text_zh"] or "",
                "rects": rects,
            }
            sents_by_block.setdefault(sr["block_id"], []).append(s_obj)
            all_sentences.append(s_obj)

        blocks = []
        for br in blk_rows:
            try:
                bbox = json.loads(br["bbox_json"])
            except Exception:
                bbox = [0, 0, 1, 0.1]
            table_data = None
            if br["table_json"]:
                try:
                    table_data = json.loads(br["table_json"])
                except Exception:
                    table_data = None
            img_name = Path(br["image_path"]).name if br["image_path"] else ""
            blocks.append(
                {
                    "id": br["id"],
                    "page_num": br["page_num"],
                    "order_index": br["order_index"],
                    "column_index": br["column_index"],
                    "block_type": br["block_type"],
                    "bbox": bbox,
                    "text_en": br["text_en"] or "",
                    "text_zh": br["text_zh"] or "",
                    "latex_or_html": br["latex_or_html"] or "",
                    "table_json": table_data,
                    "image_url": f"/api/papers/{paper_id}/figures/{img_name}" if img_name else "",
                    "is_hidden": bool(br["is_hidden"]),
                    "sentences": sents_by_block.get(br["id"], []),
                }
            )

        hl_rows = conn.execute(
            "SELECT * FROM highlights WHERE paper_id = ? ORDER BY page_num ASC, created_at ASC", (paper_id,)
        ).fetchall()
        highlights = []
        for hr in hl_rows:
            try:
                rects = json.loads(hr["rects_json"])
            except Exception:
                rects = []
            highlights.append(
                {
                    "id": hr["id"],
                    "paper_id": hr["paper_id"],
                    "block_id": hr["block_id"] or "",
                    "sentence_id": hr["sentence_id"] or "",
                    "page_num": hr["page_num"],
                    "rects": rects,
                    "selected_text": hr["selected_text"],
                    "color": hr["color"],
                    "note_text": hr["note_text"] or "",
                    "created_at": hr["created_at"],
                }
            )

        return {
            "paper": paper,
            "sections": sections,
            "blocks": blocks,
            "sentences": all_sentences,
            "highlights": highlights,
        }


@router.get("/papers/{paper_id}/pdf")
def get_paper_pdf(paper_id: str) -> FileResponse:
    with db_session() as conn:
        row = conn.execute("SELECT pdf_path, title FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="论文不存在")
        pdf_path = Path(row["pdf_path"])
        if not pdf_path.exists():
            raise HTTPException(status_code=404, detail="PDF 原文件丢失")
        return FileResponse(
            path=str(pdf_path),
            media_type="application/pdf",
            filename=f"{paper_id}.pdf",
            headers={"Cache-Control": "no-cache, must-revalidate"},
        )


@router.get("/papers/{paper_id}/cover")
def get_paper_cover(paper_id: str) -> FileResponse:
    with db_session() as conn:
        row = conn.execute("SELECT cover_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row or not row["cover_path"]:
            raise HTTPException(status_code=404, detail="封面不存在")
        cover_path = Path(row["cover_path"])
        if not cover_path.exists():
            raise HTTPException(status_code=404, detail="封面文件不存在")
        return FileResponse(
            path=str(cover_path),
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )


@router.get("/papers/{paper_id}/figures/{filename}")
@router.get("/papers/{paper_id}/assets/{filename}")
def get_paper_figure(paper_id: str, filename: str) -> FileResponse:
    # 防止路径穿越
    safe_name = Path(filename).name
    fig_path = get_paper_asset_dir(paper_id) / "figures" / safe_name
    if not fig_path.exists():
        raise HTTPException(status_code=404, detail="插图不存在")
    return FileResponse(path=str(fig_path), media_type="image/png")


# -------------------- 流式轻编辑模式与恢复 --------------------

@router.patch("/papers/{paper_id}/blocks/{block_id}")
def edit_block(paper_id: str, block_id: str, payload: BlockEditRequest) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute(
            "SELECT * FROM blocks WHERE id = ? AND paper_id = ?", (block_id, paper_id)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="内容块不存在")

        # 首次编辑保存备份，支持一键恢复
        if not row["original_backup_json"]:
            backup = {
                "text_en": row["text_en"],
                "text_zh": row["text_zh"],
                "block_type": row["block_type"],
                "is_hidden": row["is_hidden"],
            }
            conn.execute(
                "UPDATE blocks SET original_backup_json = ? WHERE id = ?",
                (json.dumps(backup, ensure_ascii=False), block_id),
            )

        new_en = payload.text_en if payload.text_en is not None else row["text_en"]
        new_zh = payload.text_zh if payload.text_zh is not None else row["text_zh"]
        new_type = payload.block_type if payload.block_type is not None else row["block_type"]
        new_hidden = (1 if payload.is_hidden else 0) if payload.is_hidden is not None else row["is_hidden"]

        conn.execute(
            "UPDATE blocks SET text_en = ?, text_zh = ?, block_type = ?, is_hidden = ? WHERE id = ?",
            (new_en, new_zh, new_type, new_hidden, block_id),
        )

        # 若修改了原文文本，同步更新该块的句子拆分并尽量保留旧坐标矩形
        if payload.text_en is not None and payload.text_en != row["text_en"]:
            old_sents = conn.execute(
                "SELECT rects_json, text_zh FROM sentences WHERE block_id = ? ORDER BY sent_index ASC",
                (block_id,),
            ).fetchall()
            fallback_rects = json.loads(old_sents[0]["rects_json"]) if old_sents else []
            new_sents = split_plain_text_into_sentences(new_en)
            conn.execute("DELETE FROM sentences WHERE block_id = ?", (block_id,))
            for idx, stext in enumerate(new_sents):
                r_json = old_sents[idx]["rects_json"] if idx < len(old_sents) else json.dumps(fallback_rects)
                zh_val = old_sents[idx]["text_zh"] if idx < len(old_sents) else ""
                conn.execute(
                    "INSERT INTO sentences (id, paper_id, block_id, sent_index, text_en, text_zh, rects_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (f"{block_id}_s{idx}", paper_id, block_id, idx, stext, zh_val, r_json),
                )

        return {"ok": True}


@router.post("/papers/{paper_id}/blocks/merge")
def merge_adjacent_blocks(paper_id: str, payload: BlockMergeRequest) -> dict[str, Any]:
    with db_session() as conn:
        t_row = conn.execute("SELECT * FROM blocks WHERE id = ? AND paper_id = ?", (payload.target_block_id, paper_id)).fetchone()
        s_row = conn.execute("SELECT * FROM blocks WHERE id = ? AND paper_id = ?", (payload.source_block_id, paper_id)).fetchone()
        if not t_row or not s_row:
            raise HTTPException(status_code=404, detail="待合并的段落块不存在")

        merged_en = f"{(t_row['text_en'] or '').rstrip()} {(s_row['text_en'] or '').lstrip()}".strip()
        merged_zh = f"{(t_row['text_zh'] or '').rstrip()}{(s_row['text_zh'] or '').lstrip()}".strip()

        conn.execute(
            "UPDATE blocks SET text_en = ?, text_zh = ? WHERE id = ?",
            (merged_en, merged_zh, payload.target_block_id),
        )
        # 把源块的句子追加到目标块下
        existing_max = conn.execute(
            "SELECT COALESCE(MAX(sent_index), -1) FROM sentences WHERE block_id = ?",
            (payload.target_block_id,),
        ).fetchone()[0]
        src_sents = conn.execute(
            "SELECT * FROM sentences WHERE block_id = ? ORDER BY sent_index ASC",
            (payload.source_block_id,),
        ).fetchall()
        for idx, sr in enumerate(src_sents):
            conn.execute(
                "UPDATE sentences SET block_id = ?, sent_index = ? WHERE id = ?",
                (payload.target_block_id, int(existing_max) + 1 + idx, sr["id"]),
            )
        conn.execute("UPDATE blocks SET is_hidden = 1 WHERE id = ?", (payload.source_block_id,))
        return {"ok": True}


@router.post("/papers/{paper_id}/blocks/insert")
def insert_block(paper_id: str, payload: BlockInsertRequest) -> dict[str, Any]:
    with db_session() as conn:
        if payload.after_block_id:
            ref = conn.execute("SELECT order_index, page_num FROM blocks WHERE id = ? AND paper_id = ?", (payload.after_block_id, paper_id)).fetchone()
            base_order = int(ref["order_index"]) + 1 if ref else 0
            page_num = int(ref["page_num"]) if ref else payload.page_num
        else:
            max_o = conn.execute("SELECT COALESCE(MAX(order_index), -1) FROM blocks WHERE paper_id = ?", (paper_id,)).fetchone()[0]
            base_order = int(max_o) + 1
            page_num = payload.page_num

        conn.execute(
            "UPDATE blocks SET order_index = order_index + 1 WHERE paper_id = ? AND order_index >= ?",
            (paper_id, base_order),
        )
        new_id = f"{paper_id}_custom_{uuid.uuid4().hex[:8]}"
        conn.execute(
            """
            INSERT INTO blocks (id, paper_id, page_num, order_index, column_index, block_type, bbox_json, text_en, text_zh)
            VALUES (?, ?, ?, ?, 0, ?, '[0.08,0.1,0.92,0.16]', ?, ?)
            """,
            (new_id, paper_id, page_num, base_order, payload.block_type, payload.text_en, payload.text_zh),
        )
        sents = split_plain_text_into_sentences(payload.text_en)
        for idx, stext in enumerate(sents):
            conn.execute(
                "INSERT INTO sentences (id, paper_id, block_id, sent_index, text_en, text_zh, rects_json) VALUES (?, ?, ?, ?, ?, ?, '[]')",
                (f"{new_id}_s{idx}", paper_id, new_id, idx, stext, payload.text_zh if idx == 0 else ""),
            )
        return {"ok": True, "block_id": new_id}


@router.post("/papers/{paper_id}/blocks/restore-hidden")
def restore_hidden_blocks(paper_id: str) -> dict[str, Any]:
    """一键恢复所有轻编辑中误删（隐藏）或修改的块。"""
    with db_session() as conn:
        conn.execute("UPDATE blocks SET is_hidden = 0 WHERE paper_id = ?", (paper_id,))
        backed = conn.execute(
            "SELECT id, original_backup_json FROM blocks WHERE paper_id = ? AND original_backup_json != ''",
            (paper_id,),
        ).fetchall()
        for b in backed:
            try:
                data = json.loads(b["original_backup_json"])
                conn.execute(
                    "UPDATE blocks SET text_en = ?, text_zh = ?, block_type = ?, is_hidden = ? WHERE id = ?",
                    (data["text_en"], data["text_zh"], data["block_type"], data["is_hidden"], b["id"]),
                )
            except Exception:
                continue
    return {"ok": True}
