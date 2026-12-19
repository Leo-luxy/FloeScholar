"""FloeScholar 全局配置与本地数据目录管理（含 PaperList 无损自动迁移）。"""

from __future__ import annotations

import os
import shutil
import sqlite3
import sys
from pathlib import Path

APP_NAME = "FloeScholar"
APP_VERSION = "1.0.0"


def _resolve_project_root() -> Path:
    """定位应用根目录（兼容源码开发、app_bundle 与 PyInstaller 冻结运行环境）。"""
    env_root = os.environ.get("FLOESCHOLAR_APP_ROOT") or os.environ.get("PAPERLIST_APP_ROOT")
    if env_root:
        candidate = Path(env_root).expanduser()
        if (candidate / "backend" / "static").exists():
            return candidate
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        meipass_path = Path(meipass)
        if (meipass_path / "backend" / "static").exists():
            return meipass_path
        return meipass_path
    if env_root:
        return Path(env_root).expanduser()
    return Path(__file__).resolve().parent.parent


# 项目根目录（可通过环境变量指定，便于打包为 .app / .dmg 时定位资源）
PROJECT_ROOT = _resolve_project_root()

# 静态前端产物目录
STATIC_DIR = PROJECT_ROOT / "backend" / "static"


def _migrate_legacy_paperlist_dir(legacy: Path, base: Path) -> None:
    """将历史 PaperList 本地数据目录（数据库、PDF 原文、封面、笔记、缓存）无损迁移到 FloeScholar。"""
    legacy_db = legacy / "paperlist.db"
    if legacy_db.exists():
        try:
            c = sqlite3.connect(str(legacy_db), timeout=5.0)
            c.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            c.close()
        except Exception:
            pass
    base.mkdir(parents=True, exist_ok=True)
    for item in legacy.iterdir():
        if item.name.endswith(("-wal", "-shm")):
            continue
        dst = base / ("floescholar.db" if item.name == "paperlist.db" else item.name)
        if dst.exists():
            continue
        if item.is_dir():
            shutil.copytree(item, dst, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dst)


# 本地数据存储目录：默认 ~/Library/Application Support/FloeScholar
# 可通过 FLOESCHOLAR_DATA_DIR / PAPERLIST_DATA_DIR 覆盖以支持测试隔离
def get_data_dir() -> Path:
    custom = os.environ.get("FLOESCHOLAR_DATA_DIR") or os.environ.get("PAPERLIST_DATA_DIR")
    if custom:
        base = Path(custom).expanduser().resolve()
        base.mkdir(parents=True, exist_ok=True)
        return base

    support_root = Path.home() / "Library" / "Application Support"
    base = support_root / APP_NAME
    legacy = support_root / "PaperList"
    if legacy.exists() and not (base / "floescholar.db").exists() and not (base / "paperlist.db").exists():
        _migrate_legacy_paperlist_dir(legacy, base)
    base.mkdir(parents=True, exist_ok=True)
    return base


def get_db_path() -> Path:
    d = get_data_dir()
    new_db = d / "floescholar.db"
    old_db = d / "paperlist.db"
    if old_db.exists() and not new_db.exists():
        try:
            c = sqlite3.connect(str(old_db), timeout=5.0)
            c.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            c.close()
        except Exception:
            pass
        old_db.rename(new_db)
    return new_db


def get_papers_dir() -> Path:
    d = get_data_dir() / "papers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_notes_dir() -> Path:
    d = get_data_dir() / "notes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_cache_dir() -> Path:
    d = get_data_dir() / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_paper_asset_dir(paper_id: str) -> Path:
    d = get_papers_dir() / paper_id
    d.mkdir(parents=True, exist_ok=True)
    return d


DEFAULT_PERSONAS = [
    {
        "id": "standard",
        "name": "标准风格",
        "description": "清晰严谨的学术解读，直击核心结论与机制并标注原文引用。",
        "system_prompt": (
            "你是一位严谨、清晰、精通科研论文精读的学术助手。请紧密结合论文原文与当前上下文回答用户问题。"
            "回答应条理清晰、直击核心，重点用 Markdown 排版，公式使用 LaTeX（行内 $...$，块级 $$...$$）。"
            "每个关键结论后都必须附上精确引用标记，格式严格为 [[章节名 · p.页码 | block_id]]。"
            "如果原文片段中没有提供某些数字或实验细节，请明确说明原文未提及，绝不编造。"
        ),
    },
    {
        "id": "simple",
        "name": "简单易懂",
        "description": "通俗直白的类比与浅显语言，零门槛讲透核心直觉。",
        "system_prompt": (
            "请用「简单易懂」的语言给用户讲解：尽量避开晦涩术语，多用贴近日常生活的直观类比，"
            "把论文的核心思路、关键设计与为什么这样做讲清楚，语气自然平实。"
            "关键处保留核心英文名词并附上 [[章节名 · p.页码 | block_id]] 引用。"
        ),
    },
    {
        "id": "detailed",
        "name": "详细步骤",
        "description": "从符号定义、张量维度到每一步推导零跳步拆解。",
        "system_prompt": (
            "请用「详细步骤」模式讲解：从最基础的函数/符号定义开始，逐行拆解输入输出张量维度、"
            "每一步矩阵运算、归一化/缩放原因以及上下层模块衔接，不跳过中间推导步骤。"
            "每处依据严格用 [[章节名 · p.页码 | block_id]] 标出出处。"
        ),
    },
    {
        "id": "seminar",
        "name": "组会预演",
        "description": "提炼汇报必背要点与关键数字，预判导师追问与稳妥答法。",
        "system_prompt": (
            "请用「组会预演」模式回答：1）提炼组会汇报必须讲清的核心机制与关键定量结果；"
            "2）列出导师和同行最可能追问的 2-3 个尖锐问题（如设计动机、代价与局限）并给出高分答法；"
            "3）若原文未交代某些对比细节，明确提醒直接说明原文未给、切忌硬编。"
            "每处依据附上 [[章节名 · p.页码 | block_id]]。"
        ),
    },
]

DEFAULT_PROVIDERS = [
    {
        "id": "siliconflow",
        "name": "SiliconFlow",
        "kind": "official",
        "api_type": "openai",
        "base_url": "https://api.siliconflow.cn/v1",
        "api_key": "",
        "enabled": True,
        "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen2.5-72B-Instruct", "Pro/deepseek-ai/DeepSeek-R1"],
    },
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "kind": "official",
        "api_type": "openai",
        "base_url": "https://api.deepseek.com/v1",
        "api_key": "",
        "enabled": True,
        "models": ["deepseek-chat", "deepseek-reasoner"],
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "kind": "official",
        "api_type": "openai",
        "base_url": "https://api.openai.com/v1",
        "api_key": "",
        "enabled": True,
        "models": ["gpt-4.1-mini", "gpt-4.1", "gpt-4o", "o4-mini"],
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "kind": "official",
        "api_type": "anthropic",
        "base_url": "https://api.anthropic.com",
        "api_key": "",
        "enabled": True,
        "models": ["claude-sonnet-4-20250514", "claude-3-5-haiku-latest"],
    },
    {
        "id": "gemini",
        "name": "Google Gemini",
        "kind": "official",
        "api_type": "openai",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "api_key": "",
        "enabled": True,
        "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "kind": "official",
        "api_type": "openai",
        "base_url": "https://openrouter.ai/api/v1",
        "api_key": "",
        "enabled": True,
        "models": ["anthropic/claude-sonnet-4", "google/gemini-2.5-flash", "deepseek/deepseek-chat-v3-0324"],
    },
]
