/** PaperList REST + SSE 客户端及 macOS Swift WKWebView 原生桥接 */

import type {
  AppSettings,
  CareerStatsResponse,
  ChatAttachmentItem,
  ChatSession,
  DictionaryResult,
  DiscoverPaper,
  FolderItem,
  HighlightColor,
  HighlightItem,
  NoteEntryItem,
  Paper,
  PaperDetail,
  PdfRect,
} from '../types';

declare global {
  interface Window {
    webkit?: {
      messageHandlers?: {
        paperlistNative?: {
          postMessage: (msg: Record<string, unknown>) => void;
        };
      };
    };
  }
}

export function isMacNativeShell(): boolean {
  return Boolean(window.webkit?.messageHandlers?.paperlistNative);
}

export function nativeOpenNewWindow(paperId?: string): void {
  const handler = window.webkit?.messageHandlers?.paperlistNative;
  if (handler) {
    handler.postMessage({ action: 'openNewWindow', paperId: paperId || '' });
  } else {
    const url = paperId ? `${window.location.origin}/?paper=${encodeURIComponent(paperId)}` : window.location.origin;
    window.open(url, '_blank', 'width=1360,height=860');
  }
}

export function nativeRevealInFinder(path: string): void {
  const handler = window.webkit?.messageHandlers?.paperlistNative;
  if (handler && path) {
    handler.postMessage({ action: 'revealInFinder', path });
  }
}

export function nativeOpenExternal(url: string): void {
  const handler = window.webkit?.messageHandlers?.paperlistNative;
  if (handler) {
    handler.postMessage({ action: 'openExternal', url });
  } else {
    window.open(url, '_blank', 'noopener,noreferrer');
  }
}

export function nativeStartWindowDrag(): void {
  const handler = window.webkit?.messageHandlers?.paperlistNative;
  if (handler) {
    handler.postMessage({ action: 'startWindowDrag' });
  }
}

export function nativeSetAppearance(theme: 'light' | 'dark'): void {
  const handler = window.webkit?.messageHandlers?.paperlistNative;
  if (handler) {
    handler.postMessage({ action: 'setAppearance', theme });
  }
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let msg = `HTTP ${resp.status}`;
    try {
      const err = await resp.json();
      msg = err.detail || err.message || msg;
    } catch {
      /* ignore */
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  // 文件夹
  listFolders: () =>
    req<{ folders: FolderItem[]; total_papers: number; unclassified_count: number }>('/api/folders'),

  createFolder: (name: string, parent_id: string | null = null, color = '#3b82f6') =>
    req<FolderItem>('/api/folders', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, parent_id, color }),
    }),

  updateFolder: (id: string, patch: Partial<{ name: string; parent_id: string | null; color: string }>) =>
    req<FolderItem>(`/api/folders/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  deleteFolder: (id: string) =>
    req<{ ok: boolean }>(`/api/folders/${id}`, { method: 'DELETE' }),

  // 论文库
  listLibrary: (params: { collection?: string; folder_id?: string | null; tag?: string | null; q?: string; sort?: string }) => {
    const sp = new URLSearchParams();
    if (params.collection) sp.set('collection', params.collection);
    if (params.folder_id) sp.set('folder_id', params.folder_id);
    if (params.tag) sp.set('tag', params.tag);
    if (params.q) sp.set('q', params.q);
    if (params.sort) sp.set('sort', params.sort);
    return req<{
      papers: Paper[];
      continue_reading: Paper | null;
      collection_counts: Record<string, number>;
      tags: Array<{ name: string; count: number }>;
    }>(`/api/library?${sp.toString()}`);
  },

  importPdfFile: async (file: File, folderId?: string | null) => {
    const fd = new FormData();
    fd.append('file', file);
    if (folderId) fd.append('folder_id', folderId);
    return req<{ paper: Paper }>('/api/library/import', { method: 'POST', body: fd });
  },

  importLocalPath: (path: string, folderId?: string | null) =>
    req<{ paper: Paper }>('/api/library/import-local-path', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, folder_id: folderId || null }),
    }),

  importFromUrl: (payload: Record<string, unknown>) =>
    req<{ paper: Paper }>('/api/library/import-url', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  updatePaper: (paperId: string, patch: Record<string, unknown>) =>
    req<{ paper: Paper }>(`/api/papers/${paperId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  movePaperFolders: (paperId: string, folderIds: string[], mode: 'replace' | 'add' | 'remove' = 'replace') =>
    req<{ paper: Paper }>(`/api/papers/${paperId}/folders`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ folder_ids: folderIds, mode }),
    }),

  enrichPaper: (paperId: string) =>
    req<{ ok: boolean; paper?: Paper; message?: string }>(`/api/papers/${paperId}/enrich`, { method: 'POST' }),

  deletePaper: (paperId: string) =>
    req<{ ok: boolean }>(`/api/papers/${paperId}`, { method: 'DELETE' }),

  compareNotes: (paperIds?: string[]) => {
    const q = paperIds && paperIds.length ? `?paper_ids=${paperIds.join(',')}` : '';
    return req<{ items: Array<{ paper: Paper; markdown_content: string; highlight_count: number }> }>(
      `/api/library/compare-notes${q}`
    );
  },

  autoOrganizeUnclassified: (dry_run = true, plan?: Record<string, unknown>, include_existing = false) =>
    req<{
      ok: boolean;
      dry_run: boolean;
      include_existing?: boolean;
      new_folders?: Array<{ temp_id: string; name: string; parent_folder_id: string | null; color: string }>;
      reparent_folders?: Array<{
        folder_id: string;
        folder_name?: string;
        parent_folder_id: string;
        parent_folder_name?: string;
      }>;
      assignments?: Array<{
        paper_id: string;
        paper_title: string;
        target_folder_id: string;
        target_folder_name: string;
        target_folder_path?: string;
        tags?: string[];
        reason: string;
      }>;
      created_folders?: number;
      reparented_folders?: number;
      moved_papers?: number;
      message?: string;
      model?: string;
    }>('/api/library/auto-organize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dry_run, plan, include_existing }),
    }),

  consolidateLibraryTags: () =>
    req<{
      ok: boolean;
      paper_count: number;
      tag_count: number;
      tags: Array<{ name: string; count: number }>;
    }>('/api/library/consolidate-tags', { method: 'POST' }),

  // 阅读器
  getPaperDetail: (paperId: string) => req<PaperDetail>(`/api/papers/${paperId}`),

  editBlock: (paperId: string, blockId: string, patch: Record<string, unknown>) =>
    req<{ ok: boolean }>(`/api/papers/${paperId}/blocks/${blockId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  mergeBlocks: (paperId: string, targetBlockId: string, sourceBlockId: string) =>
    req<{ ok: boolean }>(`/api/papers/${paperId}/blocks/merge`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ target_block_id: targetBlockId, source_block_id: sourceBlockId }),
    }),

  insertBlock: (paperId: string, payload: { after_block_id?: string; page_num: number; block_type: string; text_en: string; text_zh?: string }) =>
    req<{ ok: boolean; block_id: string }>(`/api/papers/${paperId}/blocks/insert`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  restoreHiddenBlocks: (paperId: string) =>
    req<{ ok: boolean }>(`/api/papers/${paperId}/blocks/restore-hidden`, { method: 'POST' }),

  // 翻译与摘要
  translateStream: async (
    paperId: string,
    options: { target_lang?: string; priority_page?: number; force_retranslate?: boolean; block_ids?: string[] },
    onEvent: (ev: Record<string, unknown>) => void
  ) => {
    const resp = await fetch(`/api/papers/${paperId}/translate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(options),
    });
    if (!resp.ok || !resp.body) {
      const err = await resp.json().catch(() => ({ detail: '翻译请求失败' }));
      throw new Error(err.detail || '翻译请求失败');
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split('\n');
      buf = lines.pop() || '';
      for (const ln of lines) {
        if (ln.startsWith('data:')) {
          try {
            onEvent(JSON.parse(ln.slice(5).trim()));
          } catch {
            /* ignore */
          }
        }
      }
    }
  },

  generateSummary: (paperId: string) =>
    req<{ summary: { sentences: string[]; model?: string } }>(`/api/papers/${paperId}/summary`, { method: 'POST' }),

  translateSnippet: (text: string, target_lang = 'zh') =>
    req<{ translation: string; model: string }>('/api/translate-snippet', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, target_lang }),
    }),

  // 问答对话
  listChatSessions: (paperId: string) =>
    req<{ sessions: ChatSession[] }>(`/api/papers/${paperId}/chat/sessions`),

  createChatSession: (paperId: string, title = '新对话') =>
    req<{ session: ChatSession }>(`/api/papers/${paperId}/chat/sessions`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title }),
    }),

  deleteChatSession: (sessionId: string) =>
    req<{ ok: boolean }>(`/api/chat/sessions/${sessionId}`, { method: 'DELETE' }),

  streamChat: async (
    paperId: string,
    payload: {
      session_id?: string | null;
      question: string;
      persona: string;
      selected_text?: string;
      selected_block_id?: string;
      selected_page?: number;
      image_data_url?: string;
      context_items?: Array<{
        page_num?: number;
        block_id?: string;
        text?: string;
        comment?: string;
        image_data_url?: string;
      }>;
      attachments?: ChatAttachmentItem[];
      provider_override?: string;
      model_override?: string;
    },
    onEvent: (ev: Record<string, unknown>) => void
  ) => {
    const resp = await fetch(`/api/papers/${paperId}/chat/stream`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!resp.ok || !resp.body) {
      const err = await resp.json().catch(() => ({ detail: '对话请求失败' }));
      throw new Error(err.detail || '对话请求失败');
    }
    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buf = '';
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split('\n');
      buf = lines.pop() || '';
      for (const ln of lines) {
        if (ln.startsWith('data:')) {
          try {
            onEvent(JSON.parse(ln.slice(5).trim()));
          } catch {
            /* ignore */
          }
        }
      }
    }
  },

  extractChatAttachment: async (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return req<ChatAttachmentItem>('/api/chat/extract-attachment', { method: 'POST', body: fd });
  },

  getChatContextUsage: (paperId: string, params: { session_id?: string | null; provider?: string; model?: string }) => {
    const sp = new URLSearchParams();
    if (params.session_id) sp.set('session_id', params.session_id);
    if (params.provider) sp.set('provider', params.provider);
    if (params.model) sp.set('model', params.model);
    return req<{
      model: string;
      context_limit: number;
      used_tokens: number;
      used_pct?: number;
      remaining_tokens: number;
      remaining_pct: number;
    }>(`/api/papers/${paperId}/chat/context-usage?${sp.toString()}`);
  },

  quickAsk: (query: string, paper_id?: string | null) =>
    req<{ answer: string; model: string }>('/api/ai/quick-ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, paper_id }),
    }),

  // 高亮与 Markdown 笔记
  getNotes: (paperId: string) =>
    req<{
      note_md_path: string;
      note_md_filename: string;
      markdown_content: string;
      highlights: HighlightItem[];
      ai_summary_note?: string;
      note_entries?: NoteEntryItem[];
      free_notes?: string;
    }>(`/api/papers/${paperId}/notes`),

  saveNotes: (paperId: string, content: string) =>
    req<{ ok: boolean }>(`/api/papers/${paperId}/notes`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ content }),
    }),

  deleteNoteEntry: (paperId: string, entryId: string) =>
    req<{
      ok: boolean;
      deleted_entry_id: string;
      markdown_content: string;
      ai_summary_note?: string;
      note_entries?: NoteEntryItem[];
      free_notes?: string;
    }>(`/api/papers/${paperId}/notes/entries/${encodeURIComponent(entryId)}`, {
      method: 'DELETE',
    }),

  createHighlight: (
    paperId: string,
    payload: {
      block_id: string;
      sentence_id?: string;
      page_num: number;
      rects: PdfRect[];
      selected_text: string;
      color: HighlightColor;
      note_text?: string;
    }
  ) =>
    req<{ highlight: HighlightItem; markdown_content: string }>(`/api/papers/${paperId}/highlights`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteHighlight: (highlightId: string) =>
    req<{ ok: boolean; markdown_content: string }>(`/api/highlights/${highlightId}`, { method: 'DELETE' }),

  generateAiNotes: (paperId: string) =>
    req<{ ai_note: string; markdown_content: string; model: string }>(`/api/papers/${paperId}/notes/generate-ai`, {
      method: 'POST',
    }),

  appendPaperNote: (paperId: string, title: string, content: string) =>
    req<{
      ok: boolean;
      markdown_content: string;
      ai_summary_note?: string;
      note_entries?: NoteEntryItem[];
      free_notes?: string;
    }>(`/api/papers/${paperId}/notes/append`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title, content }),
    }),

  // 离线词典
  lookupWord: (word: string) => req<DictionaryResult>(`/api/dictionary?word=${encodeURIComponent(word)}`),

  // 找论文
  discoverPapers: (q: string, source = 'all') =>
    req<{ results: DiscoverPaper[] }>(`/api/discover/search?q=${encodeURIComponent(q)}&source=${source}`),

  // 设置
  getSettings: () => req<AppSettings>('/api/settings'),

  updateSettingsSection: (
    section: 'general' | 'personas' | 'global_ai_rules' | 'model_routing' | 'network',
    value: unknown
  ) =>
    req<{ ok: boolean }>(`/api/settings/${section}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ value }),
    }),

  updateProvider: (providerId: string, patch: Record<string, unknown>) =>
    req<{ ok: boolean }>(`/api/settings/providers/${providerId}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),

  saveGateway: (payload: Record<string, unknown>) =>
    req<{ ok: boolean; id: string }>('/api/settings/gateways', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteGateway: (id: string) => req<{ ok: boolean }>(`/api/settings/gateways/${id}`, { method: 'DELETE' }),

  saveLocalModel: (payload: Record<string, unknown>) =>
    req<{ ok: boolean; id: string }>('/api/settings/local-models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  deleteLocalModel: (id: string) => req<{ ok: boolean }>(`/api/settings/local-models/${id}`, { method: 'DELETE' }),

  detectLocalModels: () => req<{ ok: boolean; detected: unknown[]; local_models: unknown[] }>('/api/settings/detect-local', { method: 'POST' }),

  testConnection: (payload: Record<string, unknown>) =>
    req<{ ok: boolean; message: string; models?: string[] }>('/api/settings/test-connection', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  fetchProviderModels: (payload: Record<string, unknown>) =>
    req<{ ok: boolean; models: string[]; message: string }>('/api/settings/fetch-models', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  clearUsage: () => req<{ ok: boolean }>('/api/settings/usage', { method: 'DELETE' }),

  // 阅读生涯与时长心跳
  sendReadingHeartbeat: (paper_id: string, delta_sec = 15, current_page = 1) =>
    req<{ ok: boolean; today_duration_sec?: number; total_duration_sec?: number }>('/api/stats/heartbeat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paper_id, delta_sec, current_page }),
    }),

  getCareerStats: () => req<CareerStatsResponse>('/api/stats/career'),
};
