/** PaperList 全局类型定义 */

export type ThemeMode = 'dark' | 'light';
export type PageTone = 'white' | 'warm' | 'dark';
export type ReaderViewMode = 'split' | 'reflow' | 'original' | 'translated';
export type HighlightColor = 'amber' | 'teal' | 'blue' | 'rose';
export type MainTab = 'reader' | 'library' | 'discover' | 'career';

export interface AiContextItem {
  id: string;
  pageNum?: number;
  blockId?: string;
  text: string;
  comment?: string;
  imageDataUrl?: string;
}

export interface CareerStatsResponse {
  overview: {
    completed_papers: number;
    reading_papers: number;
    total_papers: number;
    total_duration_sec: number;
    today_duration_sec: number;
    current_streak_days: number;
    longest_streak_days: number;
    total_pages_read: number;
    total_highlights: number;
    total_ai_questions: number;
  };
  heatmap: Array<{
    date: string;
    duration_sec: number;
    minutes: number;
    level: number;
    papers: Array<{ id: string; title: string }>;
  }>;
  recent_14d: Array<{
    date: string;
    label: string;
    minutes: number;
    duration_sec: number;
  }>;
  rhythm_14d_summary?: {
    total_minutes: number;
    active_days: number;
    active_avg_minutes: number;
    peak_day: string;
    peak_minutes: number;
    daily_goal_minutes: number;
    today_minutes: number;
  };
  keyword_cloud: Array<{
    text: string;
    count: number;
    weight: number;
    paper_count: number;
    paper_ids: string[];
  }>;
  keyword_graph?: {
    nodes: Array<{
      id: string;
      text: string;
      count: number;
      weight: number;
      paper_count: number;
      tier: number;
      paper_ids: string[];
    }>;
    edges: Array<{
      source: string;
      target: string;
      strength: number;
    }>;
  };
  folder_stats: Array<{
    id: string;
    name: string;
    color: string;
    total: number;
    completed: number;
    duration_sec: number;
  }>;
  top_papers: Array<{
    id: string;
    title: string;
    title_zh: string;
    venue: string;
    year: number | null;
    read_status: string;
    read_progress: number;
    duration_sec: number;
    highlight_count: number;
  }>;
}

export interface PdfRect {
  page: number;
  x: number; // 0..1 归一化坐标
  y: number;
  w: number;
  h: number;
}

export interface FolderItem {
  id: string;
  name: string;
  parent_id: string | null;
  color: string;
  sort_order: number;
  paper_count: number;
  created_at: string;
}

export interface PaperSummary {
  sentences: string[];
  model?: string;
}

export interface Paper {
  id: string;
  title: string;
  title_zh: string;
  authors: string[];
  year: number | null;
  venue: string;
  source: string;
  arxiv_id: string;
  doi: string;
  abstract: string;
  pdf_path: string;
  cover_url: string;
  page_count: number;
  read_status: 'unread' | 'reading' | 'read';
  read_progress: number;
  last_page: number;
  last_scroll: number;
  last_section: string;
  is_pinned: boolean;
  parse_mode: 'arxiv_html' | 'pdf_layout';
  parse_status: string;
  translation_status: 'none' | 'translating' | 'partial' | 'done';
  translated_blocks: number;
  total_translatable_blocks: number;
  target_lang: string;
  summary: PaperSummary | null;
  note_md_path: string;
  folder_ids: string[];
  tags: string[];
  last_opened_at: string | null;
  created_at: string;
}

export interface SectionItem {
  id: string;
  level: number;
  number_label: string;
  title_en: string;
  title_zh: string;
  page_num: number;
  block_id: string;
  order_index: number;
}

export interface SentenceUnit {
  id: string;
  block_id: string;
  sent_index: number;
  text_en: string;
  text_zh: string;
  rects: PdfRect[];
}

export interface TableJson {
  rows_en: string[][];
  rows_zh: string[][];
}

export interface ContentBlock {
  id: string;
  page_num: number;
  order_index: number;
  column_index: number;
  block_type: 'heading' | 'paragraph' | 'figure' | 'equation' | 'table' | 'caption' | 'footnote' | 'reference';
  bbox: number[]; // [x0, y0, x1, y1]
  text_en: string;
  text_zh: string;
  latex_or_html: string;
  table_json: TableJson | null;
  image_url: string;
  is_hidden: boolean;
  sentences: SentenceUnit[];
}

export interface HighlightItem {
  id: string;
  paper_id: string;
  block_id: string;
  sentence_id: string;
  page_num: number;
  rects: PdfRect[];
  selected_text: string;
  color: HighlightColor;
  note_text: string;
  created_at: string;
}

export interface NoteEntryItem {
  id: string;
  title: string;
  content: string;
  created_at: string;
}

export interface PaperDetail {
  paper: Paper;
  sections: SectionItem[];
  blocks: ContentBlock[];
  sentences: SentenceUnit[];
  highlights: HighlightItem[];
}

export interface CitationRef {
  label: string;
  block_id: string;
  page: number;
}

export interface ChatAttachmentItem {
  name: string;
  kind: 'image' | 'file';
  mime_type?: string;
  size?: number;
  text_content?: string;
  image_data_url?: string;
  preview?: string;
}

export interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  citations: CitationRef[];
  reasoning_text: string;
  persona: string;
  model_used: string;
  image_data_url: string;
  context_items?: Array<{
    page_num?: number;
    block_id?: string;
    text?: string;
    comment?: string;
    image_data_url?: string;
  }>;
  attachments?: ChatAttachmentItem[];
  prompt_tokens: number;
  completion_tokens: number;
  created_at: string;
}

export interface ChatSession {
  id: string;
  paper_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: ChatMessage[];
}

export interface DictionaryResult {
  word: string;
  lemma?: string;
  found: boolean;
  phonetic: string;
  pos: string;
  meaning: string;
  entries?: Array<{ pos: string; meaning: string }>;
  parts?: Array<{
    word: string;
    phonetic: string;
    pos: string;
    meaning: string;
    entries?: Array<{ pos: string; meaning: string }>;
  }>;
  source: string;
}

export interface DiscoverPaper {
  id: string;
  source: string;
  source_label?: string;
  arxiv_id: string;
  doi: string;
  title: string;
  authors: string[];
  authors_detail?: Array<{ name: string; affiliation: string }>;
  year: number | null;
  publication_date?: string;
  venue: string;
  volume_issue?: string;
  abstract: string;
  concepts?: string[];
  is_open_access?: boolean;
  pdf_url: string;
  web_url?: string;
  scholar_url?: string;
  cnki_url?: string;
  bibtex?: string;
  citation_count: number | null;
}

export interface PersonaConfig {
  id: string;
  name: string;
  description: string;
  system_prompt: string;
}

export interface ProviderConfig {
  id: string;
  name: string;
  kind?: string;
  api_type: string;
  base_url: string;
  configured?: boolean;
  api_key_masked?: string;
  enabled?: boolean;
  models: string[];
  use_proxy?: boolean;
  status?: string;
}

export interface AppSettings {
  general: {
    theme: ThemeMode;
    language: string;
    target_lang: string;
    default_reader_mode: ReaderViewMode;
    auto_translate_on_open: boolean;
    enable_openalex_enrichment: boolean;
    enable_arxiv_html: boolean;
    enable_dynamic_highlight: boolean;
    glass_opacity?: number;
  };
  personas: PersonaConfig[];
  global_ai_rules?: string;
  model_routing: {
    translation_provider: string;
    translation_model: string;
    qa_provider: string;
    qa_model: string;
    summary_provider: string;
    summary_model: string;
  };
  providers: ProviderConfig[];
  gateways: ProviderConfig[];
  local_models: ProviderConfig[];
  network: {
    http_proxy: string;
    use_system_proxy: boolean;
    request_timeout_sec: number;
  };
  data_dir: string;
  usage: {
    total_prompt_tokens: number;
    total_completion_tokens: number;
    total_tokens: number;
    breakdown: Array<{
      provider: string;
      model: string;
      task_type: string;
      pt: number;
      ct: number;
      calls: number;
    }>;
  };
}
