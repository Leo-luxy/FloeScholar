"""论文库、多级文件夹分类、导入与元数据管理路由。"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile

from ..config import get_cache_dir, get_notes_dir, get_paper_asset_dir
from ..db import db_session, get_setting, utc_now_iso
from ..models import (
    AutoOrganizeRequest,
    FolderCreate,
    FolderUpdate,
    ImportLocalPathRequest,
    ImportUrlRequest,
    PaperFolderMove,
    PaperUpdate,
)
from ..services.arxiv_html_engine import enrich_parsed_with_arxiv_html, fetch_arxiv_html
from ..services.llm_gateway import chat_completion, get_global_ai_rules_prefix, resolve_endpoint_with_auto_local
from ..services.metadata_enricher import (
    normalize_canonical_tag,
    verify_and_enrich_pdf_metadata,
)
from ..services.pdf_layout_engine import is_journal_masthead_or_banner, is_junk_title, parse_pdf_document

router = APIRouter(prefix="/api", tags=["library"])


def _slugify(text: str, fallback: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")[:64]
    return slug or fallback


def _extract_json_dict(raw: str) -> dict[str, Any]:
    """容错解析 AI 返回的 JSON 对象，剥离围栏、前导解释与尾随逗号。"""
    from ..services.translator_service import strip_json_fence

    cleaned = strip_json_fence(raw or "").strip()
    if not cleaned:
        raise ValueError("AI 未返回有效 JSON 正文（可能因推理过程耗尽输出长度）")
    cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass
    first = cleaned.find("{")
    if first != -1:
        obj, _ = json.JSONDecoder().raw_decode(cleaned[first:])
        if isinstance(obj, dict):
            return obj
    raise ValueError("AI 返回内容中未包含合法 JSON 对象")


def _get_top_library_tags(conn: Any, limit: int = 35) -> list[str]:
    rows = conn.execute(
        """
        SELECT t.name, COUNT(pt.paper_id) AS cnt
        FROM tags t
        JOIN paper_tags pt ON pt.tag_id = t.id
        GROUP BY t.id
        ORDER BY cnt DESC, t.name ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [r["name"] for r in rows]


def _prune_orphan_tags(conn: Any) -> None:
    conn.execute("DELETE FROM tags WHERE id NOT IN (SELECT DISTINCT tag_id FROM paper_tags)")


def _upsert_paper_tags(conn: Any, paper_id: str, tag_names: list[str], replace: bool = False) -> list[str]:
    """写入或合并高共性论文标签，自动归一化同义词、剔除重复项并清理孤立标签。"""
    if replace:
        conn.execute("DELETE FROM paper_tags WHERE paper_id = ?", (paper_id,))
    saved: list[str] = []
    seen_low: set[str] = set()
    for raw in tag_names:
        clean = normalize_canonical_tag(str(raw or ""))
        if not (2 <= len(clean) <= 20):
            continue
        low = clean.lower()
        if low in seen_low:
            continue
        seen_low.add(low)
        trow = conn.execute("SELECT id FROM tags WHERE LOWER(name) = ?", (low,)).fetchone()
        if trow:
            tid = trow["id"]
        else:
            tid = str(uuid.uuid4())[:10]
            conn.execute("INSERT INTO tags (id, name) VALUES (?, ?)", (tid, clean))
        conn.execute(
            "INSERT OR IGNORE INTO paper_tags (paper_id, tag_id) VALUES (?, ?)",
            (paper_id, tid),
        )
        saved.append(clean)
    _prune_orphan_tags(conn)
    return saved


def _sync_paper_title_artifacts(
    conn: Any,
    paper_id: str,
    old_title: str,
    new_title: str,
    note_md_path_str: str = "",
) -> None:
    """标题更新或纠偏后，同步更新首页目录首条标题及 .md 笔记文件一级标题。"""
    clean_new = (new_title or "").strip()
    if not clean_new or clean_new == (old_title or "").strip():
        return

    first_sec = conn.execute(
        """
        SELECT id, title_en FROM sections
        WHERE paper_id = ? AND page_num = 1 AND order_index = 0 AND COALESCE(number_label, '') = ''
        LIMIT 1
        """,
        (paper_id,),
    ).fetchone()
    if first_sec:
        sec_t = (first_sec["title_en"] or "").strip()
        if (
            sec_t == (old_title or "").strip()
            or is_junk_title(sec_t)
            or is_journal_masthead_or_banner(sec_t, 0.05)
            or len(sec_t) < len(clean_new)
        ):
            conn.execute(
                "UPDATE sections SET title_en = ?, title_zh = '' WHERE id = ?",
                (clean_new, first_sec["id"]),
            )

    if note_md_path_str:
        md_path = Path(note_md_path_str)
        if md_path.exists():
            try:
                content = md_path.read_text(encoding="utf-8", errors="ignore")
                lines = content.splitlines()
                if lines and lines[0].startswith("# "):
                    lines[0] = f"# {clean_new}"
                    md_path.write_text("\n".join(lines) + ("\n" if content.endswith("\n") else ""), encoding="utf-8")
            except Exception:
                pass


def _hydrate_paper_row(
    conn: Any,
    row: Any,
    *,
    folder_ids: list[str] | None = None,
    tags: list[str] | None = None,
    include_summary: bool = True,
) -> dict[str, Any]:
    pid = row["id"]
    if folder_ids is None:
        folder_rows = conn.execute(
            "SELECT folder_id FROM paper_folders WHERE paper_id = ?", (pid,)
        ).fetchall()
        folder_ids = [r["folder_id"] for r in folder_rows]
    if tags is None:
        tag_rows = conn.execute(
            "SELECT t.name FROM tags t JOIN paper_tags pt ON pt.tag_id = t.id WHERE pt.paper_id = ? ORDER BY t.name",
            (pid,),
        ).fetchall()
        tags = [r["name"] for r in tag_rows]
    summary = None
    row_keys = row.keys() if hasattr(row, "keys") else ()
    if include_summary and "summary_json" in row_keys and row["summary_json"]:
        try:
            summary = json.loads(row["summary_json"])
        except Exception:
            summary = None
    authors: list[str] = []
    if row["authors"]:
        try:
            authors = json.loads(row["authors"])
        except Exception:
            authors = []
    cover_url = ""
    if row["cover_path"]:
        cp = Path(row["cover_path"])
        try:
            ver = int(cp.stat().st_mtime) if cp.exists() else 0
        except Exception:
            ver = 0
        cover_url = f"/api/papers/{pid}/cover?v={ver}" if ver else f"/api/papers/{pid}/cover"
    return {
        "id": pid,
        "title": row["title"],
        "title_zh": row["title_zh"] or "",
        "authors": authors,
        "year": row["year"],
        "venue": row["venue"] or "",
        "source": row["source"] or "PDF",
        "arxiv_id": row["arxiv_id"] or "",
        "doi": row["doi"] or "",
        "abstract": row["abstract"] or "",
        "pdf_path": row["pdf_path"],
        "cover_url": cover_url,
        "page_count": row["page_count"] or 0,
        "read_status": row["read_status"] or "unread",
        "read_progress": round(float(row["read_progress"] or 0.0), 1),
        "last_page": row["last_page"] or 1,
        "last_scroll": float(row["last_scroll"] or 0.0),
        "last_section": row["last_section"] or "",
        "is_pinned": bool(row["is_pinned"]),
        "parse_mode": row["parse_mode"] or "pdf_layout",
        "parse_status": row["parse_status"] or "done",
        "translation_status": row["translation_status"] or "none",
        "translated_blocks": row["translated_blocks"] or 0,
        "total_translatable_blocks": row["total_translatable_blocks"] or 0,
        "target_lang": row["target_lang"] or "zh",
        "summary": summary,
        "note_md_path": row["note_md_path"] or "",
        "folder_ids": folder_ids,
        "tags": tags,
        "last_opened_at": row["last_opened_at"],
        "created_at": row["created_at"],
    }


def _persist_parsed_result(
    paper_id: str,
    parsed_doc: Any,
    parse_mode: str,
    override_meta: dict[str, Any] | None = None,
) -> None:
    meta = override_meta or {}
    title = (meta.get("title") or parsed_doc.title or "Untitled Paper").strip()
    authors = meta.get("authors") or parsed_doc.authors or []
    year = meta.get("year")
    venue = meta.get("venue") or ("arXiv" if parsed_doc.arxiv_id else "")
    abstract = meta.get("abstract") or parsed_doc.abstract or ""
    arxiv_id = meta.get("arxiv_id") or parsed_doc.arxiv_id or ""
    doi = meta.get("doi") or parsed_doc.doi or ""
    source = meta.get("source") or ("ARXIV" if arxiv_id else "PDF")

    translatable_count = sum(
        1 for b in parsed_doc.blocks if b["block_type"] in {"heading", "paragraph", "caption", "table", "footnote"}
    )

    with db_session() as conn:
        conn.execute(
            """
            UPDATE papers
            SET title = ?, authors = ?, year = COALESCE(?, year), venue = ?, source = ?,
                arxiv_id = ?, doi = ?, abstract = ?, page_count = ?, parse_mode = ?,
                parse_status = 'done', total_translatable_blocks = ?
            WHERE id = ?
            """,
            (
                title,
                json.dumps(authors, ensure_ascii=False),
                year,
                venue,
                source,
                arxiv_id,
                doi,
                abstract,
                parsed_doc.page_count,
                parse_mode,
                translatable_count,
                paper_id,
            ),
        )
        conn.execute("DELETE FROM sentences WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM blocks WHERE paper_id = ?", (paper_id,))
        conn.execute("DELETE FROM sections WHERE paper_id = ?", (paper_id,))

        for sec in parsed_doc.sections:
            conn.execute(
                """
                INSERT INTO sections (id, paper_id, level, number_label, title_en, title_zh, page_num, block_id, order_index)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sec["id"],
                    paper_id,
                    sec["level"],
                    sec["number_label"],
                    sec["title_en"],
                    sec.get("title_zh", ""),
                    sec["page_num"],
                    sec["block_id"],
                    sec["order_index"],
                ),
            )

        for blk in parsed_doc.blocks:
            conn.execute(
                """
                INSERT INTO blocks (id, paper_id, page_num, order_index, column_index, block_type, bbox_json,
                                    text_en, text_zh, latex_or_html, table_json, image_path, is_hidden)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    blk["id"],
                    paper_id,
                    blk["page_num"],
                    blk["order_index"],
                    blk["column_index"],
                    blk["block_type"],
                    json.dumps(blk["bbox"]),
                    blk["text_en"],
                    blk.get("text_zh", ""),
                    blk.get("latex_or_html", ""),
                    json.dumps(blk["table_json"], ensure_ascii=False) if blk.get("table_json") else "",
                    blk.get("image_path", ""),
                    blk.get("is_hidden", 0),
                ),
            )

        for sent in parsed_doc.sentences:
            conn.execute(
                """
                INSERT INTO sentences (id, paper_id, block_id, sent_index, text_en, text_zh, rects_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sent["id"],
                    paper_id,
                    sent["block_id"],
                    sent["sent_index"],
                    sent["text_en"],
                    sent.get("text_zh", ""),
                    json.dumps(sent["rects"]),
                ),
            )


async def import_pdf_file_core(
    src_pdf: Path,
    folder_id: str | None = None,
    preset_meta: dict[str, Any] | None = None,
    original_filename: str = "",
) -> dict[str, Any]:
    """统一入库流程：复制 PDF -> 本地版面解析 -> (可选) arXiv HTML 增强 -> 多源元数据严格校验与 AI 首页兜底 -> 生成 .md 笔记文件。"""
    if not src_pdf.exists():
        raise HTTPException(status_code=404, detail="找不到指定的 PDF 文件")

    paper_id = str(uuid.uuid4())[:12]
    asset_dir = get_paper_asset_dir(paper_id)
    dest_pdf = asset_dir / "source.pdf"
    shutil.copy2(src_pdf, dest_pdf)

    cover_path = asset_dir / "cover.png"
    notes_dir = get_notes_dir()
    now = utc_now_iso()

    raw_hint = Path(original_filename).stem if original_filename else src_pdf.stem
    prelim_title = (preset_meta or {}).get("title") or ("正在解析文献..." if is_junk_title(raw_hint) else raw_hint)
    note_md_path = notes_dir / f"{_slugify(prelim_title, paper_id)}-{paper_id[:6]}.md"
    created_new_note = not note_md_path.exists()
    if created_new_note:
        note_md_path.write_text(f"# {prelim_title}\n\n> 本地文献笔记 · FloeScholar\n\n", encoding="utf-8")

    with db_session() as conn:
        conn.execute(
            """
            INSERT INTO papers (id, title, pdf_path, cover_path, note_md_path, parse_status, created_at)
            VALUES (?, ?, ?, ?, ?, 'parsing', ?)
            """,
            (paper_id, prelim_title, str(dest_pdf), str(cover_path), str(note_md_path), now),
        )
        if folder_id:
            f_exists = conn.execute("SELECT id FROM folders WHERE id = ?", (folder_id,)).fetchone()
            if f_exists:
                conn.execute(
                    "INSERT OR IGNORE INTO paper_folders (paper_id, folder_id) VALUES (?, ?)",
                    (paper_id, folder_id),
                )

    try:
        # 在线程池中执行 PyMuPDF CPU 密集型版面推断，并传入原始文件名防 source.pdf 误命名
        parsed = await asyncio.to_thread(parse_pdf_document, dest_pdf, asset_dir, paper_id, original_filename or src_pdf.name)
        parse_mode = "pdf_layout"

        general_cfg = get_setting("general", {}) or {}
        merged_meta = dict(preset_meta or {})
        effective_arxiv_id = merged_meta.get("arxiv_id") or parsed.arxiv_id

        # arXiv HTML 官方网页版增强
        if effective_arxiv_id and general_cfg.get("enable_arxiv_html", True):
            html_str = await fetch_arxiv_html(effective_arxiv_id, get_cache_dir())
            if html_str:
                parsed.blocks, parsed.sentences, enriched = enrich_parsed_with_arxiv_html(
                    html_str, parsed.blocks, parsed.sentences
                )
                if enriched:
                    parse_mode = "arxiv_html"

        with db_session() as conn:
            existing_tags = _get_top_library_tags(conn)

        # 导入即强制走一遍：PDF 首页视觉提取 + 内容接地校验 + AI 首页核验 + 公开库交叉验证 + 高共性标签生成
        verify_res = await verify_and_enrich_pdf_metadata(
            dest_pdf,
            original_filename=original_filename or src_pdf.name,
            existing_meta=merged_meta,
            enable_external=bool(general_cfg.get("enable_openalex_enrichment", True)),
            existing_tags=existing_tags,
        )
        verified_meta = verify_res["meta"]
        for k, v in verified_meta.items():
            if v:
                merged_meta[k] = v

        _persist_parsed_result(paper_id, parsed, parse_mode, merged_meta)
        auto_tags = verify_res.get("tags") or []

        with db_session() as conn:
            if auto_tags:
                _upsert_paper_tags(conn, paper_id, auto_tags, replace=False)
            row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
            _sync_paper_title_artifacts(conn, paper_id, prelim_title, row["title"], row["note_md_path"] or "")
            return _hydrate_paper_row(conn, row)
    except Exception:
        # 解析或元数据核验失败时原子回滚，防止库内残留 parse_status='parsing' 的半成品记录
        with db_session() as conn:
            conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
        shutil.rmtree(asset_dir, ignore_errors=True)
        if created_new_note and note_md_path.exists():
            try:
                note_md_path.unlink()
            except Exception:
                pass
        raise


# -------------------- 文件夹 CRUD --------------------

@router.get("/folders")
def list_folders() -> dict[str, Any]:
    with db_session() as conn:
        rows = conn.execute(
            "SELECT * FROM folders ORDER BY sort_order ASC, created_at ASC"
        ).fetchall()
        rel_rows = conn.execute(
            "SELECT pf.folder_id, pf.paper_id FROM paper_folders pf JOIN papers p ON p.id = pf.paper_id"
        ).fetchall()
        direct_papers: dict[str, set[str]] = {}
        for rr in rel_rows:
            direct_papers.setdefault(rr["folder_id"], set()).add(rr["paper_id"])

        children_map: dict[str, list[str]] = {}
        for r in rows:
            if r["parent_id"]:
                children_map.setdefault(r["parent_id"], []).append(r["id"])

        memo: dict[str, set[str]] = {}

        def collect_recursive_papers(fid: str, visited: set[str] | None = None) -> set[str]:
            if fid in memo:
                return memo[fid]
            vis = set(visited or set())
            if fid in vis:
                return set()
            vis.add(fid)
            acc = set(direct_papers.get(fid, set()))
            for cid in children_map.get(fid, []):
                acc.update(collect_recursive_papers(cid, vis))
            memo[fid] = acc
            return acc

        total_papers = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        unclassified_count = conn.execute(
            "SELECT COUNT(*) FROM papers p WHERE NOT EXISTS (SELECT 1 FROM paper_folders pf WHERE pf.paper_id = p.id)"
        ).fetchone()[0]
        folders = [
            {
                "id": r["id"],
                "name": r["name"],
                "parent_id": r["parent_id"],
                "color": r["color"] or "#3b82f6",
                "sort_order": r["sort_order"] or 0,
                "paper_count": len(collect_recursive_papers(r["id"])),
                "created_at": r["created_at"],
            }
            for r in rows
        ]
        return {
            "folders": folders,
            "total_papers": int(total_papers),
            "unclassified_count": int(unclassified_count),
        }


@router.post("/folders")
def create_folder(payload: FolderCreate) -> dict[str, Any]:
    fid = str(uuid.uuid4())[:10]
    now = utc_now_iso()
    with db_session() as conn:
        if payload.parent_id:
            parent = conn.execute("SELECT id FROM folders WHERE id = ?", (payload.parent_id,)).fetchone()
            if not parent:
                raise HTTPException(status_code=404, detail="父文件夹不存在")
        max_order = conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM folders").fetchone()[0]
        conn.execute(
            "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (fid, payload.name.strip(), payload.parent_id, payload.color, int(max_order) + 1, now),
        )
        row = conn.execute("SELECT * FROM folders WHERE id = ?", (fid,)).fetchone()
        return {
            "id": row["id"],
            "name": row["name"],
            "parent_id": row["parent_id"],
            "color": row["color"],
            "sort_order": row["sort_order"],
            "paper_count": 0,
            "created_at": row["created_at"],
        }


@router.patch("/folders/{folder_id}")
def update_folder(folder_id: str, payload: FolderUpdate) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="文件夹不存在")
        if payload.parent_id == folder_id:
            raise HTTPException(status_code=400, detail="不能将文件夹设为自身的子文件夹")
        new_name = payload.name.strip() if payload.name is not None else row["name"]
        new_parent = payload.parent_id if payload.parent_id is not None else row["parent_id"]
        if new_parent == "":
            new_parent = None
        new_color = payload.color if payload.color is not None else row["color"]
        new_order = payload.sort_order if payload.sort_order is not None else row["sort_order"]
        conn.execute(
            "UPDATE folders SET name = ?, parent_id = ?, color = ?, sort_order = ? WHERE id = ?",
            (new_name, new_parent, new_color, new_order, folder_id),
        )
        updated = conn.execute("SELECT * FROM folders WHERE id = ?", (folder_id,)).fetchone()
        cnt = conn.execute("SELECT COUNT(*) FROM paper_folders WHERE folder_id = ?", (folder_id,)).fetchone()[0]
        return {
            "id": updated["id"],
            "name": updated["name"],
            "parent_id": updated["parent_id"],
            "color": updated["color"],
            "sort_order": updated["sort_order"],
            "paper_count": int(cnt),
            "created_at": updated["created_at"],
        }


@router.delete("/folders/{folder_id}")
def delete_folder(folder_id: str) -> dict[str, Any]:
    """删除文件夹但安全保留其下所有文献（自动转为未分类或保留在其他文件夹中）。"""
    with db_session() as conn:
        row = conn.execute("SELECT id FROM folders WHERE id = ?", (folder_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="文件夹不存在")
        conn.execute("DELETE FROM folders WHERE id = ?", (folder_id,))
    return {"ok": True, "deleted_folder_id": folder_id}


# -------------------- 论文库 CRUD & 导入 --------------------

@router.get("/library")
def list_library(
    collection: str = Query("all"),
    folder_id: Optional[str] = Query(None),
    tag: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    sort: str = Query("recent"),
) -> dict[str, Any]:
    with db_session() as conn:
        # 列表页仅读取卡片展示所需的轻量字段（不读 summary_json / glossary_json / 完整长摘要），
        # 并一次性批量拉取文件夹和标签关系消除 N+1 查询
        rows = conn.execute(
            """
            SELECT id, title, title_zh, authors, year, venue, source, arxiv_id, doi,
                   substr(COALESCE(abstract, ''), 1, 260) AS abstract,
                   pdf_path, cover_path, page_count, read_status, read_progress,
                   last_page, last_scroll, last_section, is_pinned, parse_mode, parse_status,
                   translation_status, translated_blocks, total_translatable_blocks,
                   target_lang, note_md_path, last_opened_at, created_at
            FROM papers
            """
        ).fetchall()
        pf_all = conn.execute("SELECT paper_id, folder_id FROM paper_folders").fetchall()
        folders_by_paper: dict[str, list[str]] = {}
        for pf in pf_all:
            folders_by_paper.setdefault(pf["paper_id"], []).append(pf["folder_id"])

        pt_all = conn.execute(
            "SELECT pt.paper_id, t.name FROM paper_tags pt JOIN tags t ON t.id = pt.tag_id ORDER BY t.name"
        ).fetchall()
        tags_by_paper: dict[str, list[str]] = {}
        for pt in pt_all:
            tags_by_paper.setdefault(pt["paper_id"], []).append(pt["name"])

        papers = [
            _hydrate_paper_row(
                conn,
                r,
                folder_ids=folders_by_paper.get(r["id"], []),
                tags=tags_by_paper.get(r["id"], []),
                include_summary=False,
            )
            for r in rows
        ]

        # 统计合集与标签计数
        collection_counts = {
            "all": len(papers),
            "unread": sum(1 for p in papers if p["read_status"] == "unread"),
            "reading": sum(1 for p in papers if p["read_status"] == "reading"),
            "read": sum(1 for p in papers if p["read_status"] == "read"),
        }
        tag_rows = conn.execute(
            "SELECT t.name, COUNT(pt.paper_id) AS cnt FROM tags t JOIN paper_tags pt ON pt.tag_id = t.id GROUP BY t.id ORDER BY cnt DESC, t.name ASC"
        ).fetchall()
        tags_summary = [{"name": r["name"], "count": int(r["cnt"])} for r in tag_rows]

        # 如果筛选文件夹，收集该文件夹及其子文件夹 ID
        allowed_folder_ids: set[str] | None = None
        if folder_id and folder_id != "unclassified":
            all_folders = conn.execute("SELECT id, parent_id FROM folders").fetchall()
            children_map: dict[str, list[str]] = {}
            for fr in all_folders:
                if fr["parent_id"]:
                    children_map.setdefault(fr["parent_id"], []).append(fr["id"])
            allowed_folder_ids = set()
            stack = [folder_id]
            while stack:
                cur = stack.pop()
                if cur not in allowed_folder_ids:
                    allowed_folder_ids.add(cur)
                    stack.extend(children_map.get(cur, []))

        filtered: list[dict[str, Any]] = []
        q_low = (q or "").strip().lower()
        tag_low = (tag or "").strip().lstrip("#").lower()
        for p in papers:
            if collection in {"unread", "reading", "read"} and p["read_status"] != collection:
                continue
            if folder_id == "unclassified":
                if p["folder_ids"]:
                    continue
            elif allowed_folder_ids is not None:
                if not any(fid in allowed_folder_ids for fid in p["folder_ids"]):
                    continue
            if tag_low and not any(t.lower() == tag_low for t in p["tags"]):
                continue
            if q_low:
                haystack = f"{p['title']} {p['title_zh']} {' '.join(p['authors'])} {p['venue']} {p['arxiv_id']} {' '.join(p['tags'])}".lower()
                if q_low not in haystack:
                    continue
            filtered.append(p)

        # 排序：置顶永远优先
        if sort == "title":
            filtered.sort(key=lambda x: (not x["is_pinned"], x["title"].lower()))
        elif sort == "progress":
            filtered.sort(key=lambda x: (not x["is_pinned"], -x["read_progress"], x["created_at"]))
        elif sort == "added":
            filtered.sort(key=lambda x: (not x["is_pinned"], x["created_at"]), reverse=False)
            filtered.sort(key=lambda x: (0 if x["is_pinned"] else 1, -int(x["created_at"][:4]) if x["created_at"][:4].isdigit() else 0))
            # 简单按 created_at 倒序并置顶在前
            filtered.sort(key=lambda x: x["created_at"], reverse=True)
            filtered.sort(key=lambda x: 0 if x["is_pinned"] else 1)
        else:
            # recent: 最近打开优先，其次创建时间
            filtered.sort(key=lambda x: (x["last_opened_at"] or x["created_at"] or ""), reverse=True)
            filtered.sort(key=lambda x: 0 if x["is_pinned"] else 1)

        continue_reading = None
        reading_candidates = [p for p in papers if p["last_opened_at"] or p["read_status"] == "reading"]
        if reading_candidates:
            reading_candidates.sort(key=lambda x: x["last_opened_at"] or x["created_at"], reverse=True)
            continue_reading = reading_candidates[0]

        return {
            "papers": filtered,
            "continue_reading": continue_reading,
            "collection_counts": collection_counts,
            "tags": tags_summary,
        }


@router.post("/library/import")
async def import_uploaded_pdf(
    file: UploadFile = File(...),
    folder_id: Optional[str] = Form(None),
) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="请上传有效的 .pdf 文件")
    tmp_dir = get_cache_dir() / "uploads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"{uuid.uuid4().hex}_{Path(file.filename).name}"
    with tmp_path.open("wb") as fp:
        shutil.copyfileobj(file.file, fp)
    try:
        paper = await import_pdf_file_core(tmp_path, folder_id=folder_id, original_filename=Path(file.filename).name)
        return {"paper": paper}
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


@router.post("/library/import-local-path")
async def import_local_path(payload: ImportLocalPathRequest) -> dict[str, Any]:
    src = Path(payload.path).expanduser().resolve()
    if not src.exists() or src.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="本地 PDF 路径不存在或不是 PDF 文件")
    # 若该文件之前已导入且未删除，可根据文件名+大小避免重复？还是允许打开已有或导入新副本：若完全同来源或直接新导入
    paper = await import_pdf_file_core(src, folder_id=payload.folder_id)
    return {"paper": paper}


@router.post("/library/import-url")
async def import_from_url(payload: ImportUrlRequest) -> dict[str, Any]:
    tmp_dir = get_cache_dir() / "downloads"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = tmp_dir / f"{uuid.uuid4().hex}.pdf"
    headers = {"User-Agent": "FloeScholar/1.0"}
    try:
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True, headers=headers) as client:
            r = await client.get(payload.url)
            r.raise_for_status()
            if b"%PDF" not in r.content[:1024]:
                raise HTTPException(status_code=400, detail="目标链接返回的不是有效的 PDF 文档")
            tmp_path.write_bytes(r.content)
        preset = {
            "title": payload.title,
            "authors": payload.authors,
            "year": payload.year,
            "venue": payload.venue,
            "arxiv_id": payload.arxiv_id,
            "doi": payload.doi,
            "abstract": payload.abstract,
            "source": payload.source,
        }
        paper = await import_pdf_file_core(tmp_path, folder_id=payload.folder_id, preset_meta=preset)
        return {"paper": paper}
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


@router.patch("/papers/{paper_id}")
def update_paper(paper_id: str, payload: PaperUpdate) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="论文不存在")

        fields: dict[str, Any] = {}
        if payload.title is not None:
            fields["title"] = payload.title.strip()
        if payload.title_zh is not None:
            fields["title_zh"] = payload.title_zh.strip()
        if payload.authors is not None:
            fields["authors"] = json.dumps(payload.authors, ensure_ascii=False)
        if payload.year is not None:
            fields["year"] = payload.year
        if payload.venue is not None:
            fields["venue"] = payload.venue.strip()
        if payload.arxiv_id is not None:
            fields["arxiv_id"] = payload.arxiv_id.strip()
        if payload.doi is not None:
            fields["doi"] = payload.doi.strip()
        allow_decrease = bool(payload.allow_progress_decrease)
        prev_status = row["read_status"] or "unread"
        prev_prog = float(row["read_progress"] or 0.0)

        if payload.read_status is not None:
            if not allow_decrease and prev_status == "read" and payload.read_status != "read":
                fields["read_status"] = "read"
            else:
                fields["read_status"] = payload.read_status
        if payload.read_progress is not None:
            req_prog = max(0.0, min(100.0, float(payload.read_progress)))
            if allow_decrease:
                prog = req_prog
            else:
                if prev_status == "read":
                    prog = 100.0
                else:
                    prog = max(prev_prog, req_prog)
            fields["read_progress"] = prog
            if allow_decrease:
                if payload.read_status is None:
                    fields["read_status"] = "read" if prog >= 95.0 else ("reading" if prog > 0.0 else "unread")
            else:
                if prev_status == "read" or prog >= 95.0:
                    fields["read_progress"] = 100.0
                    fields["read_status"] = "read"
                elif prog > 0.0 and fields.get("read_status", prev_status) == "unread":
                    fields["read_status"] = "reading"
        if payload.last_page is not None:
            fields["last_page"] = max(1, payload.last_page)
            fields["last_opened_at"] = utc_now_iso()
        if payload.last_scroll is not None:
            fields["last_scroll"] = payload.last_scroll
        if payload.last_section is not None:
            fields["last_section"] = payload.last_section
        if payload.is_pinned is not None:
            fields["is_pinned"] = 1 if payload.is_pinned else 0
        if payload.target_lang is not None:
            fields["target_lang"] = payload.target_lang

        if fields:
            sets = ", ".join(f"{k} = ?" for k in fields)
            conn.execute(f"UPDATE papers SET {sets} WHERE id = ?", (*fields.values(), paper_id))
            if "title" in fields:
                _sync_paper_title_artifacts(conn, paper_id, row["title"] or "", fields["title"], row["note_md_path"] or "")

        if payload.folder_ids is not None:
            conn.execute("DELETE FROM paper_folders WHERE paper_id = ?", (paper_id,))
            for fid in payload.folder_ids:
                if conn.execute("SELECT id FROM folders WHERE id = ?", (fid,)).fetchone():
                    conn.execute(
                        "INSERT OR IGNORE INTO paper_folders (paper_id, folder_id) VALUES (?, ?)",
                        (paper_id, fid),
                    )

        if payload.tags is not None:
            conn.execute("DELETE FROM paper_tags WHERE paper_id = ?", (paper_id,))
            for tname in payload.tags:
                clean_tag = tname.strip().lstrip("#")
                if not clean_tag:
                    continue
                trow = conn.execute("SELECT id FROM tags WHERE name = ?", (clean_tag,)).fetchone()
                if trow:
                    tid = trow["id"]
                else:
                    tid = str(uuid.uuid4())[:10]
                    conn.execute("INSERT INTO tags (id, name) VALUES (?, ?)", (tid, clean_tag))
                conn.execute(
                    "INSERT OR IGNORE INTO paper_tags (paper_id, tag_id) VALUES (?, ?)",
                    (paper_id, tid),
                )

        updated = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        return {"paper": _hydrate_paper_row(conn, updated)}


@router.post("/papers/{paper_id}/folders")
def move_paper_folders(paper_id: str, payload: PaperFolderMove) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="论文不存在")
        if payload.mode == "replace":
            conn.execute("DELETE FROM paper_folders WHERE paper_id = ?", (paper_id,))
        for fid in payload.folder_ids:
            if payload.mode == "remove":
                conn.execute("DELETE FROM paper_folders WHERE paper_id = ? AND folder_id = ?", (paper_id, fid))
            else:
                if conn.execute("SELECT id FROM folders WHERE id = ?", (fid,)).fetchone():
                    conn.execute(
                        "INSERT OR IGNORE INTO paper_folders (paper_id, folder_id) VALUES (?, ?)",
                        (paper_id, fid),
                    )
        updated = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        return {"paper": _hydrate_paper_row(conn, updated)}


@router.post("/papers/{paper_id}/enrich")
async def enrich_paper_metadata(paper_id: str) -> dict[str, Any]:
    """重新扫描 PDF 首页正文、执行内容接地强校验、AI 首页核验、arXiv/OpenAlex/CrossRef 交叉验证并补齐标签。"""
    with db_session() as conn:
        row = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="论文不存在")
        db_title = row["title"] or ""
        arxiv_id = row["arxiv_id"] or ""
        doi = row["doi"] or ""
        pdf_path_str = row["pdf_path"] or ""
        note_md_path_str = row["note_md_path"] or ""
        try:
            db_authors = json.loads(row["authors"] or "[]")
        except Exception:
            db_authors = []
        existing_meta = {
            "title": db_title,
            "authors": db_authors,
            "year": row["year"],
            "venue": row["venue"] or "",
            "arxiv_id": arxiv_id,
            "doi": doi,
            "abstract": row["abstract"] or "",
        }

    pdf_path = Path(pdf_path_str) if pdf_path_str else None
    if not pdf_path or not pdf_path.exists():
        return {"ok": False, "message": "找不到本地 PDF 源文件，无法重新校验"}

    with db_session() as conn:
        existing_tags = _get_top_library_tags(conn)

    general_cfg = get_setting("general", {}) or {}
    verify_res = await verify_and_enrich_pdf_metadata(
        pdf_path,
        existing_meta=existing_meta,
        enable_external=bool(general_cfg.get("enable_openalex_enrichment", True)),
        existing_tags=existing_tags,
    )
    meta = verify_res["meta"]
    sources_used = verify_res["sources_used"]
    new_tags = verify_res["tags"]
    replaced_ungrounded = bool(verify_res["replaced_ungrounded"])

    if not meta or (is_junk_title(meta.get("title", "")) and not meta.get("authors")):
        return {"ok": False, "message": "未检索到可信度足够高的匹配文献元数据，已保持原信息避免误覆盖"}

    final_title = meta.get("title") or ""
    if is_junk_title(final_title):
        final_title = ""

    # 若原记录被判定为错配或历史存在未确认脏 DOI，则用新校验字段覆盖旧值（防止旧错配作者/期刊/DOI 残留）
    clear_stale_doi = replaced_ungrounded or bool(doi and not meta.get("doi"))

    with db_session() as conn:
        if replaced_ungrounded:
            conn.execute(
                """
                UPDATE papers
                SET title = COALESCE(NULLIF(?, ''), title),
                    title_zh = '',
                    authors = ?,
                    year = ?,
                    venue = ?,
                    arxiv_id = ?,
                    doi = ?,
                    abstract = ?
                WHERE id = ?
                """,
                (
                    final_title,
                    json.dumps(meta.get("authors") or [], ensure_ascii=False),
                    meta.get("year"),
                    meta.get("venue", ""),
                    meta.get("arxiv_id", ""),
                    meta.get("doi", ""),
                    meta.get("abstract", ""),
                    paper_id,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE papers
                SET title = COALESCE(NULLIF(?, ''), title),
                    authors = CASE WHEN ? != '[]' THEN ? ELSE authors END,
                    year = COALESCE(?, year),
                    venue = COALESCE(NULLIF(?, ''), venue),
                    arxiv_id = COALESCE(NULLIF(?, ''), arxiv_id),
                    doi = CASE WHEN ? = 1 THEN ? ELSE COALESCE(NULLIF(?, ''), doi) END,
                    abstract = COALESCE(NULLIF(?, ''), abstract)
                WHERE id = ?
                """,
                (
                    final_title,
                    json.dumps(meta.get("authors") or [], ensure_ascii=False),
                    json.dumps(meta.get("authors") or [], ensure_ascii=False),
                    meta.get("year"),
                    meta.get("venue", ""),
                    meta.get("arxiv_id", ""),
                    1 if clear_stale_doi else 0,
                    meta.get("doi", ""),
                    meta.get("doi", ""),
                    meta.get("abstract", ""),
                    paper_id,
                ),
            )
        if new_tags:
            _upsert_paper_tags(conn, paper_id, new_tags, replace=replaced_ungrounded)
        if final_title:
            _sync_paper_title_artifacts(conn, paper_id, db_title, final_title, note_md_path_str)
        updated = conn.execute("SELECT * FROM papers WHERE id = ?", (paper_id,)).fetchone()
        source_desc = " + ".join(sources_used) if sources_used else "本地 PDF 解析"
        return {"ok": True, "paper": _hydrate_paper_row(conn, updated), "message": f"已完成信息校验与补全（来源：{source_desc}）"}


@router.delete("/papers/{paper_id}")
def delete_paper(paper_id: str) -> dict[str, Any]:
    with db_session() as conn:
        row = conn.execute("SELECT id, note_md_path FROM papers WHERE id = ?", (paper_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="论文不存在")
        conn.execute("DELETE FROM papers WHERE id = ?", (paper_id,))
    asset_dir = get_paper_asset_dir(paper_id)
    if asset_dir.exists():
        shutil.rmtree(asset_dir, ignore_errors=True)
    return {"ok": True, "deleted_paper_id": paper_id}


@router.get("/library/compare-notes")
def compare_notes(paper_ids: Optional[str] = Query(None)) -> dict[str, Any]:
    """比较笔记功能：并排返回多篇论文的摘要、AI 笔记与本地 Markdown 内容。"""
    with db_session() as conn:
        if paper_ids:
            ids = [i.strip() for i in paper_ids.split(",") if i.strip()]
            placeholders = ",".join("?" for _ in ids)
            rows = conn.execute(f"SELECT * FROM papers WHERE id IN ({placeholders})", ids).fetchall()
        else:
            rows = conn.execute("SELECT * FROM papers ORDER BY COALESCE(last_opened_at, created_at) DESC LIMIT 6").fetchall()
        items = []
        for r in rows:
            p = _hydrate_paper_row(conn, r)
            md_content = ""
            md_path = Path(p["note_md_path"]) if p["note_md_path"] else None
            if md_path and md_path.exists():
                md_content = md_path.read_text(encoding="utf-8", errors="ignore")
            hl_count = conn.execute("SELECT COUNT(*) FROM highlights WHERE paper_id = ?", (p["id"],)).fetchone()[0]
            items.append(
                {
                    "paper": p,
                    "markdown_content": md_content,
                    "highlight_count": int(hl_count),
                }
            )
        return {"items": items}


@router.post("/library/auto-organize")
async def auto_organize_unclassified(payload: AutoOrganizeRequest) -> dict[str, Any]:
    """AI 两级目录智能归类（一级学科大类 -> 二级研究方向小类）：支持重构扁平目录并补齐论文标签。"""
    with db_session() as conn:
        all_papers = conn.execute(
            """
            SELECT p.id, p.title, p.title_zh, p.venue, p.year, p.abstract
            FROM papers p
            WHERE COALESCE(p.parse_status, 'done') != 'parsing'
            ORDER BY p.created_at DESC
            """
        ).fetchall()
        unclassified = conn.execute(
            """
            SELECT p.id, p.title, p.title_zh, p.venue, p.year, p.abstract
            FROM papers p
            WHERE COALESCE(p.parse_status, 'done') != 'parsing'
              AND p.id NOT IN (SELECT paper_id FROM paper_folders)
            ORDER BY p.created_at DESC
            """
        ).fetchall()
        folders = conn.execute("SELECT id, name, parent_id, color FROM folders ORDER BY sort_order ASC").fetchall()
        pf_rows = conn.execute("SELECT paper_id, folder_id FROM paper_folders").fetchall()
        pt_rows = conn.execute(
            "SELECT pt.paper_id, t.name FROM paper_tags pt JOIN tags t ON t.id = pt.tag_id"
        ).fetchall()

    # 当显式请求整理全库、或当前已无“未分类”文献时，对全库目录执行大类/小类层级整理
    reorganize_all = bool(payload.include_existing) or (len(unclassified) == 0)
    target_papers = all_papers if reorganize_all else unclassified

    if not target_papers and not (payload.plan and payload.plan.get("reparent_folders")):
        return {
            "ok": True,
            "dry_run": payload.dry_run,
            "new_folders": [],
            "reparent_folders": [],
            "assignments": [],
            "message": "当前论文库为空，暂无需整理的文献。",
        }

    paper_titles = {p["id"]: p["title"] for p in all_papers}
    folder_map = {f["id"]: {"id": f["id"], "name": f["name"], "parent_id": f["parent_id"], "color": f["color"]} for f in folders}
    cur_folders_by_paper: dict[str, list[str]] = {}
    for rr in pf_rows:
        cur_folders_by_paper.setdefault(rr["paper_id"], []).append(rr["folder_id"])
    cur_tags_by_paper: dict[str, list[str]] = {}
    for tr in pt_rows:
        cur_tags_by_paper.setdefault(tr["paper_id"], []).append(tr["name"])

    if payload.dry_run or not payload.plan:
        cfg = await resolve_endpoint_with_auto_local("qa")
        if cfg is None:
            raise HTTPException(status_code=400, detail="尚未配置可用 AI 模型，请在「设置 -> 接入」中配置密钥或启动本地 Ollama。")

        existing_list = list(folder_map.values())
        abs_limit = 140 if len(target_papers) > 12 else 260
        paper_input_list = [
            {
                "id": p["id"],
                "title": p["title"],
                "title_zh": p["title_zh"] or "",
                "venue": p["venue"] or "",
                "year": p["year"],
                "abstract": (p["abstract"] or "")[:abs_limit],
                "current_folder_ids": cur_folders_by_paper.get(p["id"], []),
                "current_tags": cur_tags_by_paper.get(p["id"], []),
            }
            for p in target_papers
        ]

        rules_prefix = get_global_ai_rules_prefix()
        scope_note = (
            "对以下全库文献及现有文件夹树执行两级架构整理：若根目录下有“行为金融”“绿色金融”等细分方向平铺在根目录，请建好对应一级大类（如“金融与经济学”）并通过 reparent_folders 将它们挂到一级大类之下。"
            if reorganize_all
            else "将以下“未分类”文献归入合适的“一级大类 -> 二级细分方向”文件夹，若现有文件夹仅有大类没有小类请建二级子文件夹，若根目录下现有扁平小类缺一级大类，也可一并在 reparent_folders 中归并。"
        )
        prompt = (
            f"{rules_prefix}"
            "你是资深科研文献分类架构师。请严格按「一级学科大类 -> 二级细分方向小类」两级目录体系组织文献库，绝对不要把具体细分方向小类全都直接平铺在根目录。\n"
            f"{scope_note}\n"
            "请勿输出冗长推导过程，严格只输出合法 JSON 对象，格式如下：\n"
            "{\n"
            '  "new_folders": [\n'
            '    {"temp_id": "macro_1", "name": "一级大类名", "parent_folder_id": null, "color": "#3b82f6"},\n'
            '    {"temp_id": "sub_1", "name": "二级小类名", "parent_folder_id": "macro_1或已有大类id", "color": "#2dd4bf"}\n'
            "  ],\n"
            '  "reparent_folders": [\n'
            '    {"folder_id": "已有扁平小类id", "parent_folder_id": "macro_1或已有大类id"}\n'
            "  ],\n"
            '  "assignments": [\n'
            '    {"paper_id": "论文id", "target_folder_id": "二级小类id或sub_1", "tags": ["主题标签1", "标签2", "标签3"], "reason": "不超过16字的简明归类理由"}\n'
            "  ]\n"
            "}\n"
            "强制规则：\n"
            "1. 两级层级清晰：根目录（parent_folder_id=null）只放学科大类（如“金融与经济学”“人工智能与深度学习”）；论文必须优先落入其所属大类下的“二级小类”（如“金融与经济学/行为金融”“人工智能与深度学习/Transformer 架构”），不要只建最小一级扁平文件夹；\n"
            "2. new_folders 中父级必须排在子级之前（或引用已有文件夹 id）；\n"
            "3. reparent_folders 可把根目录已有的细分方向（如“行为金融”）升级归入对应一级大类下（无须重复新建同名文件夹）；\n"
            "4. assignments 必须覆盖全部待整理论文，并为其分配 2–3 个高共性精炼标签 tags（不含 # 号）：请优先复用共有核心范畴（例如 5–20 篇文献全库标签总数应收敛在 6–10 个高共性主题以内，避免给单篇生造细碎词、避免中英文重复、且不要与所选文件夹名完全重名）；\n"
            "5. 分类名称简练规范（2–10 个中文字符或常见简称），颜色可从 #3b82f6, #2dd4bf, #f59e0b, #a855f7, #ec4899, #10b981 选取。\n\n"
            f"已有文件夹树：\n{json.dumps(existing_list, ensure_ascii=False)}\n\n"
            f"待整理文献：\n{json.dumps(paper_input_list, ensure_ascii=False)}"
        )

        org_max_tokens = min(8192, max(6000, 2400 + len(target_papers) * 200))
        res = await chat_completion(
            cfg,
            [{"role": "user", "content": prompt}],
            task_type="qa",
            temperature=0.15,
            max_tokens=org_max_tokens,
            response_json=True,
        )
        try:
            plan_data = _extract_json_dict(res.get("content") or "")
        except Exception:
            # 论文较多或推理模型耗尽预算时，使用无摘要精简载荷与上限预算自动重试一次
            lean_list = [
                {
                    "id": p["id"],
                    "title": p["title"],
                    "venue": p["venue"] or "",
                    "year": p["year"],
                    "current_tags": cur_tags_by_paper.get(p["id"], []),
                }
                for p in target_papers
            ]
            lean_prompt = (
                f"{rules_prefix}"
                "请直接输出「一级大类 -> 二级小类」文献归类方案 JSON（不要任何思考阐述，reason 不超过 10 字），格式与字段同常规：\n"
                '{"new_folders":[{"temp_id":"macro_1","name":"...","parent_folder_id":null,"color":"#3b82f6"}],"reparent_folders":[],"assignments":[{"paper_id":"...","target_folder_id":"...","tags":["标签1","标签2"],"reason":"简短理由"}]}\n\n'
                f"已有文件夹树：\n{json.dumps(existing_list, ensure_ascii=False)}\n\n"
                f"待整理文献：\n{json.dumps(lean_list, ensure_ascii=False)}"
            )
            res_retry = await chat_completion(
                cfg,
                [{"role": "user", "content": lean_prompt}],
                task_type="qa",
                temperature=0.1,
                max_tokens=8192,
                response_json=True,
            )
            try:
                plan_data = _extract_json_dict(res_retry.get("content") or "")
            except Exception as exc:
                raise HTTPException(status_code=500, detail=f"AI 返回归类方案解析失败: {exc}") from exc

        new_folders_raw = [nf for nf in (plan_data.get("new_folders") or []) if isinstance(nf, dict)]
        reparent_raw = [rp for rp in (plan_data.get("reparent_folders") or []) if isinstance(rp, dict)]
        assignments_raw = [a for a in (plan_data.get("assignments") or []) if isinstance(a, dict)]

        # 构筑预览目录虚拟视图以便输出完整 "大类 / 小类" 路径
        virtual_nodes: dict[str, dict[str, Any]] = {
            fid: {"name": fobj["name"], "parent": fobj["parent_id"]}
            for fid, fobj in folder_map.items()
        }
        for nf in new_folders_raw:
            tid = str(nf.get("temp_id") or "")
            if tid:
                virtual_nodes[tid] = {"name": str(nf.get("name") or "新文件夹"), "parent": nf.get("parent_folder_id")}
        for rp in reparent_raw:
            fid = str(rp.get("folder_id") or "")
            if fid in virtual_nodes:
                virtual_nodes[fid]["parent"] = rp.get("parent_folder_id")

        def _path_label(node_id: str) -> str:
            parts: list[str] = []
            cur_id: str | None = node_id
            seen: set[str] = set()
            while cur_id and cur_id in virtual_nodes and cur_id not in seen and len(parts) < 4:
                seen.add(cur_id)
                parts.append(virtual_nodes[cur_id]["name"])
                cur_id = virtual_nodes[cur_id].get("parent")
            return " / ".join(reversed(parts)) if parts else node_id

        enriched_reparent = []
        for rp in reparent_raw:
            fid = str(rp.get("folder_id") or "")
            pid_new = str(rp.get("parent_folder_id") or "")
            if fid in folder_map and pid_new and pid_new != fid and pid_new in virtual_nodes:
                enriched_reparent.append(
                    {
                        "folder_id": fid,
                        "folder_name": folder_map[fid]["name"],
                        "parent_folder_id": pid_new,
                        "parent_folder_name": virtual_nodes[pid_new]["name"],
                    }
                )

        enriched_assignments = []
        for a in assignments_raw:
            pid = str(a.get("paper_id") or "")
            tid = str(a.get("target_folder_id") or "")
            if pid not in paper_titles:
                continue
            raw_tags = a.get("tags") or []
            target_fname = ((virtual_nodes.get(tid) or {}).get("name") or "").strip().lower()
            clean_tags: list[str] = []
            for t in (raw_tags if isinstance(raw_tags, list) else []):
                ct = normalize_canonical_tag(str(t))
                if 2 <= len(ct) <= 20 and ct.lower() != target_fname and ct not in clean_tags:
                    clean_tags.append(ct)
            clean_tags = clean_tags[:3]
            enriched_assignments.append(
                {
                    "paper_id": pid,
                    "paper_title": paper_titles[pid],
                    "target_folder_id": tid,
                    "target_folder_name": (virtual_nodes.get(tid) or {}).get("name") or tid,
                    "target_folder_path": _path_label(tid),
                    "tags": clean_tags,
                    "reason": str(a.get("reason") or ""),
                }
            )

        if payload.dry_run:
            return {
                "ok": True,
                "dry_run": True,
                "include_existing": reorganize_all,
                "new_folders": new_folders_raw,
                "reparent_folders": enriched_reparent,
                "assignments": enriched_assignments,
                "model": cfg["model"],
            }
        plan_to_apply = {
            "new_folders": new_folders_raw,
            "reparent_folders": enriched_reparent,
            "assignments": enriched_assignments,
            "include_existing": reorganize_all,
        }
    else:
        plan_to_apply = payload.plan

    # 执行归类方案落盘（两轮拓扑创建确保子文件夹正确挂载，接着更新扁平目录父级与论文归类/标签）
    new_folders_list = [nf for nf in (plan_to_apply.get("new_folders") or []) if isinstance(nf, dict)]
    reparent_list = [rp for rp in (plan_to_apply.get("reparent_folders") or []) if isinstance(rp, dict)]
    assignments_list = [a for a in (plan_to_apply.get("assignments") or []) if isinstance(a, dict)]
    apply_replace = bool(payload.include_existing or plan_to_apply.get("include_existing"))

    temp_to_real: dict[str, str] = {}
    created_count = 0
    reparented_count = 0
    moved_count = 0
    now = utc_now_iso()

    with db_session() as conn:
        max_order = int(conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM folders").fetchone()[0])

        # 两轮扫描按父->子依赖顺序落盘新文件夹
        pending = list(new_folders_list)
        for _ in range(3):
            if not pending:
                break
            next_pending = []
            for nf in pending:
                temp_id = str(nf.get("temp_id") or "")
                name = str(nf.get("name") or "").strip()[:80]
                if not name:
                    continue
                parent_raw = nf.get("parent_folder_id")
                if parent_raw and str(parent_raw) not in temp_to_real and not conn.execute("SELECT id FROM folders WHERE id = ?", (str(parent_raw),)).fetchone():
                    # 若父级是后续才出现的 temp_id，延后到下一轮创建
                    if any(str(x.get("temp_id") or "") == str(parent_raw) for x in pending):
                        next_pending.append(nf)
                        continue
                    parent_id = None
                else:
                    parent_id = temp_to_real.get(str(parent_raw), str(parent_raw)) if parent_raw else None

                if parent_id:
                    existing_row = conn.execute(
                        "SELECT id FROM folders WHERE name = ? AND parent_id = ?", (name, parent_id)
                    ).fetchone()
                else:
                    existing_row = conn.execute(
                        "SELECT id FROM folders WHERE name = ? AND parent_id IS NULL", (name,)
                    ).fetchone()

                if existing_row:
                    real_id = existing_row["id"]
                else:
                    real_id = str(uuid.uuid4())[:10]
                    max_order += 1
                    color = str(nf.get("color") or "#2dd4bf")
                    conn.execute(
                        "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                        (real_id, name, parent_id, color, max_order, now),
                    )
                    created_count += 1
                if temp_id:
                    temp_to_real[temp_id] = real_id
            if len(next_pending) == len(pending):
                break
            pending = next_pending

        # 将根目录下已有扁平小类归入对应一级大类（严格保持两级结构：已有子文件夹的大类不再被嵌套，防止 3 级套娃与自环）
        for rp in reparent_list:
            fid = str(rp.get("folder_id") or "")
            pid_raw = str(rp.get("parent_folder_id") or "")
            real_parent = temp_to_real.get(pid_raw, pid_raw)
            if not fid or not real_parent or fid == real_parent:
                continue
            has_kids = conn.execute("SELECT 1 FROM folders WHERE parent_id = ? LIMIT 1", (fid,)).fetchone()
            if has_kids:
                continue
            f_row = conn.execute("SELECT id FROM folders WHERE id = ?", (fid,)).fetchone()
            p_row = conn.execute("SELECT id, parent_id FROM folders WHERE id = ?", (real_parent,)).fetchone()
            if f_row and p_row and p_row["parent_id"] is None:
                conn.execute("UPDATE folders SET parent_id = ? WHERE id = ?", (real_parent, fid))
                reparented_count += 1

        # 更新论文所属二级文件夹与生效标签
        for a in assignments_list:
            pid = str(a.get("paper_id") or "")
            tid_raw = str(a.get("target_folder_id") or "")
            real_fid = temp_to_real.get(tid_raw, tid_raw)
            if (
                pid
                and real_fid
                and conn.execute("SELECT id FROM papers WHERE id = ?", (pid,)).fetchone()
                and conn.execute("SELECT id FROM folders WHERE id = ?", (real_fid,)).fetchone()
            ):
                if apply_replace:
                    conn.execute("DELETE FROM paper_folders WHERE paper_id = ?", (pid,))
                conn.execute("INSERT OR IGNORE INTO paper_folders (paper_id, folder_id) VALUES (?, ?)", (pid, real_fid))
                moved_count += 1
            raw_tags = a.get("tags") or []
            if pid and isinstance(raw_tags, list) and raw_tags:
                _upsert_paper_tags(conn, pid, raw_tags, replace=apply_replace)

        # 全库重构模式下清理重构后已完全变空的废弃叶目录（不删仍含论文或子目录的目录）
        if apply_replace:
            conn.execute(
                """
                DELETE FROM folders
                WHERE id NOT IN (SELECT DISTINCT folder_id FROM paper_folders)
                  AND id NOT IN (SELECT DISTINCT parent_id FROM folders WHERE parent_id IS NOT NULL)
                """
            )
            _prune_orphan_tags(conn)

    return {
        "ok": True,
        "dry_run": False,
        "created_folders": created_count,
        "reparented_folders": reparented_count,
        "moved_papers": moved_count,
    }


@router.post("/library/consolidate-tags")
async def consolidate_library_tags() -> dict[str, Any]:
    """在不改动现有文件夹的前提下，收敛合并全库零散标签为跨文献高共性的简洁标签集合。"""
    with db_session() as conn:
        papers = conn.execute(
            "SELECT id, title, title_zh, abstract, venue, year FROM papers WHERE COALESCE(parse_status, 'done') != 'parsing' ORDER BY created_at DESC"
        ).fetchall()
        pf_rows = conn.execute(
            "SELECT pf.paper_id, f.name AS folder_name FROM paper_folders pf JOIN folders f ON f.id = pf.folder_id"
        ).fetchall()
        pt_rows = conn.execute(
            "SELECT pt.paper_id, t.name AS tag_name FROM paper_tags pt JOIN tags t ON t.id = pt.tag_id"
        ).fetchall()

    if not papers:
        return {"ok": True, "paper_count": 0, "tag_count": 0, "tags": []}

    folders_by_paper: dict[str, list[str]] = {}
    for rr in pf_rows:
        folders_by_paper.setdefault(rr["paper_id"], []).append(rr["folder_name"])

    tags_by_paper: dict[str, list[str]] = {}
    for tr in pt_rows:
        tags_by_paper.setdefault(tr["paper_id"], []).append(tr["tag_name"])

    ai_assignments: dict[str, list[str]] = {}
    cfg = await resolve_endpoint_with_auto_local("qa")
    if cfg is not None:
        paper_briefs = [
            {
                "id": p["id"],
                "title": p["title"],
                "abstract": (p["abstract"] or "")[:220],
                "folders": folders_by_paper.get(p["id"], []),
                "old_tags": tags_by_paper.get(p["id"], []),
            }
            for p in papers
        ]
        prompt = (
            "你是科研文献知识体系整理专家。当前文献库的标签过于零散且有中英文重复，请你为全库提炼一套高共性、横跨多篇论文的精炼标签体系。\n"
            "要求：\n"
            "1. 全库总标签数尽量控制在 6–10 个高共性主题/方法标签（如：投资者关注、投资者行为、交易制度与监管、信息披露与效率、资产定价与异象、公司金融、中国A股、Transformer、LLM 等）；\n"
            "2. 同类论文必须共享相同标签，禁止同时存在中英文同义词或单篇才有的过窄碎词；\n"
            "3. 每篇论文严格分配 2–3 个最贴合的标签，且不要与该论文所属的 folders 名称完全重名；\n"
            "4. 严格返回 JSON 对象：{\"papers\": [{\"id\": \"论文id\", \"tags\": [\"标签1\", \"标签2\"]}]}\n\n"
            f"全部文献列表：\n{json.dumps(paper_briefs, ensure_ascii=False)}"
        )
        try:
            tag_max_tokens = min(8192, max(5000, 1800 + len(paper_briefs) * 140))
            res = await chat_completion(
                cfg,
                [{"role": "user", "content": prompt}],
                task_type="qa",
                temperature=0.1,
                max_tokens=tag_max_tokens,
                response_json=True,
            )
            obj = _extract_json_dict(res.get("content") or "")
            for item in (obj.get("papers") or []):
                if isinstance(item, dict) and item.get("id"):
                    ai_assignments[str(item["id"])] = [str(x) for x in (item.get("tags") or [])]
        except Exception:
            ai_assignments = {}

    with db_session() as conn:
        for p in papers:
            pid = p["id"]
            folder_lows = {fn.strip().lower() for fn in folders_by_paper.get(pid, [])}
            raw_cands = ai_assignments.get(pid) or tags_by_paper.get(pid, [])
            deduped: list[str] = []
            for raw_t in raw_cands:
                ct = normalize_canonical_tag(raw_t)
                if not (2 <= len(ct) <= 20) or ct.lower() in folder_lows or ct in deduped:
                    continue
                deduped.append(ct)
                if len(deduped) >= 3:
                    break
            if deduped or ai_assignments:
                _upsert_paper_tags(conn, pid, deduped, replace=True)
        _prune_orphan_tags(conn)

        final_tags = conn.execute(
            "SELECT t.name, COUNT(pt.paper_id) AS cnt FROM tags t JOIN paper_tags pt ON pt.tag_id = t.id GROUP BY t.id ORDER BY cnt DESC, t.name ASC"
        ).fetchall()
        tags_summary = [{"name": r["name"], "count": int(r["cnt"])} for r in final_tags]

    return {
        "ok": True,
        "paper_count": len(papers),
        "tag_count": len(tags_summary),
        "tags": tags_summary,
    }
