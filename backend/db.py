"""SQLite 数据库连接、Schema 初始化与默认设置注入。"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import DEFAULT_PERSONAS, DEFAULT_PROVIDERS, get_db_path


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS folders (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    parent_id TEXT REFERENCES folders(id) ON DELETE CASCADE,
    color TEXT DEFAULT '#3b82f6',
    sort_order INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS papers (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    title_zh TEXT DEFAULT '',
    authors TEXT DEFAULT '[]',
    year INTEGER,
    venue TEXT DEFAULT '',
    source TEXT DEFAULT 'PDF',
    arxiv_id TEXT DEFAULT '',
    doi TEXT DEFAULT '',
    abstract TEXT DEFAULT '',
    pdf_path TEXT NOT NULL,
    cover_path TEXT DEFAULT '',
    page_count INTEGER DEFAULT 0,
    read_status TEXT DEFAULT 'unread',
    read_progress REAL DEFAULT 0.0,
    last_page INTEGER DEFAULT 1,
    last_scroll REAL DEFAULT 0.0,
    last_section TEXT DEFAULT '',
    is_pinned INTEGER DEFAULT 0,
    parse_mode TEXT DEFAULT 'pdf_layout',
    parse_status TEXT DEFAULT 'pending',
    translation_status TEXT DEFAULT 'none',
    translated_blocks INTEGER DEFAULT 0,
    total_translatable_blocks INTEGER DEFAULT 0,
    target_lang TEXT DEFAULT 'zh',
    summary_json TEXT DEFAULT '',
    glossary_json TEXT DEFAULT '',
    note_md_path TEXT DEFAULT '',
    last_opened_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS paper_folders (
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    folder_id TEXT NOT NULL REFERENCES folders(id) ON DELETE CASCADE,
    PRIMARY KEY (paper_id, folder_id)
);

CREATE TABLE IF NOT EXISTS tags (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS paper_tags (
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (paper_id, tag_id)
);

CREATE TABLE IF NOT EXISTS sections (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    level INTEGER DEFAULT 1,
    number_label TEXT DEFAULT '',
    title_en TEXT NOT NULL,
    title_zh TEXT DEFAULT '',
    page_num INTEGER DEFAULT 1,
    block_id TEXT DEFAULT '',
    order_index INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS blocks (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    page_num INTEGER NOT NULL,
    order_index INTEGER NOT NULL,
    column_index INTEGER DEFAULT 0,
    block_type TEXT NOT NULL,
    bbox_json TEXT NOT NULL,
    text_en TEXT DEFAULT '',
    text_zh TEXT DEFAULT '',
    latex_or_html TEXT DEFAULT '',
    table_json TEXT DEFAULT '',
    image_path TEXT DEFAULT '',
    is_hidden INTEGER DEFAULT 0,
    original_backup_json TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sentences (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    block_id TEXT NOT NULL REFERENCES blocks(id) ON DELETE CASCADE,
    sent_index INTEGER NOT NULL,
    text_en TEXT NOT NULL,
    text_zh TEXT DEFAULT '',
    rects_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS highlights (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    block_id TEXT DEFAULT '',
    sentence_id TEXT DEFAULT '',
    page_num INTEGER NOT NULL,
    rects_json TEXT NOT NULL,
    selected_text TEXT NOT NULL,
    color TEXT DEFAULT 'amber',
    note_text TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    paper_id TEXT NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations_json TEXT DEFAULT '[]',
    reasoning_text TEXT DEFAULT '',
    persona TEXT DEFAULT 'default',
    model_used TEXT DEFAULT '',
    image_data_url TEXT DEFAULT '',
    context_items_json TEXT DEFAULT '[]',
    attachments_json TEXT DEFAULT '[]',
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS usage_logs (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    task_type TEXT NOT NULL,
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    estimated_cost_usd REAL DEFAULT 0.0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reading_sessions (
    id TEXT PRIMARY KEY,
    paper_id TEXT REFERENCES papers(id) ON DELETE CASCADE,
    date_str TEXT NOT NULL,
    duration_sec INTEGER DEFAULT 0,
    pages_viewed INTEGER DEFAULT 1,
    updated_at TEXT NOT NULL,
    UNIQUE(paper_id, date_str)
);

CREATE TABLE IF NOT EXISTS career_counters (
    key TEXT PRIMARY KEY,
    value INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_blocks_paper_page ON blocks(paper_id, page_num, order_index);
CREATE INDEX IF NOT EXISTS idx_sentences_paper_block ON sentences(paper_id, block_id, sent_index);
CREATE INDEX IF NOT EXISTS idx_sentences_block_id ON sentences(block_id);
CREATE INDEX IF NOT EXISTS idx_sections_paper ON sections(paper_id, order_index);
CREATE INDEX IF NOT EXISTS idx_highlights_paper ON highlights(paper_id, page_num);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_reading_sessions_date ON reading_sessions(date_str);
"""


DEFAULT_SETTINGS: dict[str, Any] = {
    "general": {
        "theme": "dark",
        "language": "zh-CN",
        "target_lang": "zh",
        "default_reader_mode": "split",
        "auto_translate_on_open": False,
        "enable_openalex_enrichment": True,
        "enable_arxiv_html": True,
        "enable_dynamic_highlight": False,
        "glass_opacity": 52,
    },
    "personas": DEFAULT_PERSONAS,
    "global_ai_rules": "",
    "model_routing": {
        "translation_provider": "",
        "translation_model": "",
        "qa_provider": "",
        "qa_model": "",
        "summary_provider": "",
        "summary_model": "",
    },
    "providers": DEFAULT_PROVIDERS,
    "gateways": [],
    "local_models": [],
    "network": {
        "http_proxy": "",
        "use_system_proxy": True,
        "request_timeout_sec": 90,
    },
}


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(get_db_path()), check_same_thread=False, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


@contextmanager
def db_session() -> Iterator[sqlite3.Connection]:
    conn = get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def increment_career_counter(conn: sqlite3.Connection, key: str, delta: int = 1) -> int:
    conn.execute(
        "INSERT INTO career_counters (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = career_counters.value + excluded.value",
        (key, max(0, int(delta))),
    )
    row = conn.execute("SELECT value FROM career_counters WHERE key = ?", (key,)).fetchone()
    return int(row["value"]) if row else 0


def get_career_counter(conn: sqlite3.Connection, key: str) -> int:
    row = conn.execute("SELECT value FROM career_counters WHERE key = ?", (key,)).fetchone()
    return int(row["value"]) if row else 0


def calibrate_paper_translation_progress(conn: sqlite3.Connection, paper_id: str) -> None:
    """按需校准单篇论文的单句标题块译文与已译块计数（在打开单篇论文时执行，避免启动全库扫描）。"""
    conn.execute(
        """
        UPDATE sentences
        SET text_zh = (SELECT text_zh FROM blocks WHERE blocks.id = sentences.block_id)
        WHERE paper_id = ?
          AND trim(coalesce(text_zh, '')) = ''
          AND (SELECT COUNT(*) FROM sentences s2 WHERE s2.block_id = sentences.block_id) = 1
          AND (SELECT trim(coalesce(text_zh, '')) FROM blocks WHERE blocks.id = sentences.block_id) != ''
        """,
        (paper_id,),
    )
    pr = conn.execute(
        "SELECT translation_status, total_translatable_blocks FROM papers WHERE id = ?",
        (paper_id,),
    ).fetchone()
    if not pr:
        return
    done_real = int(
        conn.execute(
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
    )
    total_t = pr["total_translatable_blocks"] or 0
    new_status = pr["translation_status"]
    if pr["translation_status"] == "done" and total_t > 0 and done_real < total_t:
        new_status = "partial"
    if done_real != 0 or new_status != pr["translation_status"]:
        conn.execute(
            "UPDATE papers SET translated_blocks = ?, translation_status = ? WHERE id = ?",
            (done_real, new_status, paper_id),
        )


def init_db() -> None:
    with db_session() as conn:
        conn.executescript(SCHEMA_SQL)
        # 无损补齐既有库 chat_messages 新增上下文与附件列
        cm_cols = {r["name"] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
        if "context_items_json" not in cm_cols:
            conn.execute("ALTER TABLE chat_messages ADD COLUMN context_items_json TEXT DEFAULT '[]'")
        if "attachments_json" not in cm_cols:
            conn.execute("ALTER TABLE chat_messages ADD COLUMN attachments_json TEXT DEFAULT '[]'")

        # 幂等路径迁移：先探测是否存在旧 PaperList 路径，仅命中时才扫描更新 blocks，避免日常启动扫全表
        old_seg = "/Application Support/PaperList/"
        new_seg = "/Application Support/FloeScholar/"
        has_legacy_paths = conn.execute(
            "SELECT 1 FROM papers WHERE pdf_path LIKE ? OR cover_path LIKE ? OR note_md_path LIKE ? LIMIT 1",
            (f"%{old_seg}%", f"%{old_seg}%", f"%{old_seg}%"),
        ).fetchone()
        if has_legacy_paths:
            for col in ("pdf_path", "cover_path", "note_md_path"):
                conn.execute(
                    f"UPDATE papers SET {col} = REPLACE({col}, ?, ?) WHERE {col} LIKE ?",
                    (old_seg, new_seg, f"%{old_seg}%"),
                )
            conn.execute(
                "UPDATE blocks SET image_path = REPLACE(image_path, ?, ?) WHERE image_path LIKE ?",
                (old_seg, new_seg, f"%{old_seg}%"),
            )

        for key, value in DEFAULT_SETTINGS.items():
            row = conn.execute("SELECT key, value_json FROM settings WHERE key = ?", (key,)).fetchone()
            if row is None:
                conn.execute(
                    "INSERT INTO settings (key, value_json) VALUES (?, ?)",
                    (key, json.dumps(value, ensure_ascii=False)),
                )
            elif key == "general":
                try:
                    cur_g = json.loads(row["value_json"])
                    if "enable_dynamic_highlight" not in cur_g:
                        cur_g["enable_dynamic_highlight"] = False
                        conn.execute(
                            "UPDATE settings SET value_json = ? WHERE key = 'general'",
                            (json.dumps(cur_g, ensure_ascii=False),),
                        )
                except Exception:
                    pass
            elif key == "personas":
                # 仅清理最早期遗留 id（允许用户自由增加自定义讲解风格，不再因数量 != 4 而重置）
                try:
                    cur_p = json.loads(row["value_json"])
                    ids = {p.get("id") for p in cur_p if isinstance(p, dict)}
                    if "grandma" in ids or "elementary" in ids or "reviewer" in ids or not cur_p:
                        conn.execute(
                            "UPDATE settings SET value_json = ? WHERE key = 'personas'",
                            (json.dumps(DEFAULT_PERSONAS, ensure_ascii=False),),
                        )
                except Exception:
                    pass

        # 永久生涯计数与当前记录取最大值同步，确保删除高亮或对话后总次数仍保留
        cur_hl = int(conn.execute("SELECT COUNT(*) FROM highlights").fetchone()[0])
        cur_qa = int(conn.execute("SELECT COUNT(*) FROM chat_messages WHERE role = 'user'").fetchone()[0])
        for c_key, c_val in (("total_highlights_created", cur_hl), ("total_ai_questions_asked", cur_qa)):
            conn.execute(
                "INSERT INTO career_counters (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = MAX(career_counters.value, excluded.value)",
                (c_key, c_val),
            )

        # 初始化阅读生涯历史基线（仅当 reading_sessions 为空且库中已有在读/已读文献时）
        rs_cnt = conn.execute("SELECT COUNT(*) FROM reading_sessions").fetchone()[0]
        if rs_cnt == 0:
            seeded_papers = conn.execute(
                "SELECT id, page_count, read_progress, read_status, last_page FROM papers WHERE read_status IN ('reading', 'read') OR read_progress > 0"
            ).fetchall()
            if seeded_papers:
                today_str = datetime.now().strftime("%Y-%m-%d")
                now_iso = utc_now_iso()
                for sp in seeded_papers:
                    est_pages = max(1, round((sp["page_count"] or 1) * max(10.0, sp["read_progress"] or 0) / 100.0))
                    est_sec = max(180, est_pages * 240)
                    conn.execute(
                        "INSERT OR IGNORE INTO reading_sessions (id, paper_id, date_str, duration_sec, pages_viewed, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?)",
                        (f"seed_{sp['id']}", sp["id"], today_str, est_sec, sp["last_page"] or 1, now_iso),
                    )


def get_setting(key: str, default: Any = None) -> Any:
    with db_session() as conn:
        row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default


def set_setting(key: str, value: Any) -> None:
    with db_session() as conn:
        conn.execute(
            "INSERT INTO settings (key, value_json) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
            (key, json.dumps(value, ensure_ascii=False)),
        )
