"""PaperList Pydantic 数据模型定义。"""

from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    parent_id: Optional[str] = None
    color: str = "#3b82f6"


class FolderUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    parent_id: Optional[str] = None
    color: Optional[str] = None
    sort_order: Optional[int] = None


class PaperUpdate(BaseModel):
    title: Optional[str] = None
    title_zh: Optional[str] = None
    authors: Optional[list[str]] = None
    year: Optional[int] = None
    venue: Optional[str] = None
    arxiv_id: Optional[str] = None
    doi: Optional[str] = None
    read_status: Optional[Literal["unread", "reading", "read"]] = None
    read_progress: Optional[float] = None
    allow_progress_decrease: Optional[bool] = False
    last_page: Optional[int] = None
    last_scroll: Optional[float] = None
    last_section: Optional[str] = None
    is_pinned: Optional[bool] = None
    folder_ids: Optional[list[str]] = None
    tags: Optional[list[str]] = None
    target_lang: Optional[str] = None


class PaperFolderMove(BaseModel):
    folder_ids: list[str]
    mode: Literal["replace", "add", "remove"] = "replace"


class ImportLocalPathRequest(BaseModel):
    path: str
    folder_id: Optional[str] = None


class ImportUrlRequest(BaseModel):
    url: str
    title: Optional[str] = None
    authors: Optional[list[str]] = None
    year: Optional[int] = None
    venue: Optional[str] = None
    arxiv_id: Optional[str] = None
    doi: Optional[str] = None
    abstract: Optional[str] = None
    source: str = "ARXIV"
    folder_id: Optional[str] = None


class BlockEditRequest(BaseModel):
    text_en: Optional[str] = None
    text_zh: Optional[str] = None
    block_type: Optional[str] = None
    is_hidden: Optional[bool] = None


class BlockMergeRequest(BaseModel):
    target_block_id: str
    source_block_id: str


class BlockInsertRequest(BaseModel):
    after_block_id: Optional[str] = None
    page_num: int = 1
    block_type: str = "paragraph"
    text_en: str
    text_zh: str = ""


class TranslateRequest(BaseModel):
    target_lang: str = "zh"
    priority_page: Optional[int] = None
    force_retranslate: bool = False
    block_ids: Optional[list[str]] = None


class HighlightCreate(BaseModel):
    block_id: str = ""
    sentence_id: str = ""
    page_num: int
    rects: list[dict[str, Any]]
    selected_text: str
    color: Literal["amber", "teal", "blue", "rose"] = "amber"
    note_text: str = ""


class HighlightUpdate(BaseModel):
    color: Optional[Literal["amber", "teal", "blue", "rose"]] = None
    note_text: Optional[str] = None


class NotesContentUpdate(BaseModel):
    content: str


class ContextSnippetItem(BaseModel):
    page_num: Optional[int] = None
    block_id: str = ""
    text: str = ""
    comment: str = ""
    image_data_url: str = ""


class ChatAttachmentItem(BaseModel):
    name: str
    kind: Literal["image", "file"]
    mime_type: str = ""
    size: int = 0
    text_content: str = ""
    image_data_url: str = ""


class ChatMessageRequest(BaseModel):
    session_id: Optional[str] = None
    question: str
    persona: str = "standard"
    selected_text: str = ""
    selected_block_id: str = ""
    selected_page: Optional[int] = None
    image_data_url: str = ""
    scope_note: str = ""
    context_items: list[ContextSnippetItem] = []
    attachments: list[ChatAttachmentItem] = []
    model_override: Optional[str] = None
    provider_override: Optional[str] = None


class NoteAppendRequest(BaseModel):
    title: str = "AI 对话记录"
    content: str


class AutoOrganizeRequest(BaseModel):
    dry_run: bool = True
    plan: Optional[dict[str, Any]] = None
    include_existing: bool = False


class ChatSessionCreate(BaseModel):
    title: str = "新对话"


class GatewayCreate(BaseModel):
    id: Optional[str] = None
    name: str
    base_url: str
    api_key: str = ""
    models: list[str] = []
    use_proxy: bool = False


class LocalModelCreate(BaseModel):
    id: Optional[str] = None
    name: str
    base_url: str
    models: list[str] = []


class TestConnectionRequest(BaseModel):
    provider_id: Optional[str] = None
    api_type: str = "openai"
    base_url: str
    api_key: str = ""
    model: str = ""
    use_proxy: bool = False


class SettingsUpdateRequest(BaseModel):
    value: Any


class QuickAskRequest(BaseModel):
    query: str
    paper_id: Optional[str] = None
    model_override: Optional[str] = None
    provider_override: Optional[str] = None


class ReadingHeartbeatRequest(BaseModel):
    paper_id: str
    delta_sec: int = Field(default=15, ge=1, le=60)
    current_page: int = 1
