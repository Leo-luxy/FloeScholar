import React, { useEffect, useState } from 'react';
import { FolderOpen, Sparkles, Trash2 } from 'lucide-react';
import type { HighlightItem, NoteEntryItem } from '../../types';
import { api, isMacNativeShell, nativeRevealInFinder } from '../../api/client';
import { RichMarkdown } from '../Common/RichMarkdown';

interface NotesPanelProps {
  paperId: string;
  highlights: HighlightItem[];
  notesRefreshNonce?: number;
  onJumpPage: (page: number, blockId?: string) => void;
  onDeleteHighlight: (hlId: string) => Promise<void>;
  onOpenImage?: (url: string, caption?: string) => void;
}

const HL_BORDER: Record<string, string> = {
  amber: '#f59e0b',
  teal: '#2dd4bf',
  blue: '#3b82f6',
  rose: '#f43f5e',
};

function formatNoteTime(iso: string): string {
  if (!iso) return '';
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return '';
  const m = String(dt.getMonth() + 1).padStart(2, '0');
  const d = String(dt.getDate()).padStart(2, '0');
  const hh = String(dt.getHours()).padStart(2, '0');
  const mm = String(dt.getMinutes()).padStart(2, '0');
  return `${m}/${d} ${hh}:${mm}`;
}

export const NotesPanel: React.FC<NotesPanelProps> = ({
  paperId,
  highlights,
  notesRefreshNonce = 0,
  onJumpPage,
  onDeleteHighlight,
  onOpenImage,
}) => {
  const [mdContent, setMdContent] = useState('');
  const [mdPath, setMdPath] = useState('');
  const [mdFilename, setMdFilename] = useState('notes.md');
  const [aiSummaryNote, setAiSummaryNote] = useState('');
  const [noteEntries, setNoteEntries] = useState<NoteEntryItem[]>([]);
  const [freeNotes, setFreeNotes] = useState('');
  const [tabMode, setTabMode] = useState<'rendered' | 'cards' | 'markdown'>('rendered');
  const [generating, setGenerating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  const loadNotes = async () => {
    const res = await api.getNotes(paperId);
    setMdContent(res.markdown_content);
    setMdPath(res.note_md_path);
    setMdFilename(res.note_md_filename);
    setAiSummaryNote(res.ai_summary_note || '');
    setNoteEntries(res.note_entries || []);
    setFreeNotes(res.free_notes || '');
  };

  useEffect(() => {
    void loadNotes();
  }, [paperId, highlights.length, notesRefreshNonce]);

  const handleGenerateAiNotes = async () => {
    setGenerating(true);
    try {
      const res = await api.generateAiNotes(paperId);
      setMdContent(res.markdown_content);
      await loadNotes();
      setTabMode('rendered');
    } catch (e) {
      alert(`生成失败：${e instanceof Error ? e.message : '未知错误'}`);
    } finally {
      setGenerating(false);
    }
  };

  const handleSaveMd = async (nextVal: string) => {
    setMdContent(nextVal);
    setSaving(true);
    try {
      await api.saveNotes(paperId, nextVal);
      await loadNotes();
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteEntry = async (entryId: string) => {
    setDeletingId(entryId);
    try {
      const res = await api.deleteNoteEntry(paperId, entryId);
      setMdContent(res.markdown_content);
      setAiSummaryNote(res.ai_summary_note || '');
      setNoteEntries(res.note_entries || []);
      setFreeNotes(res.free_notes || '');
    } catch (e) {
      alert(`删除笔记失败：${e instanceof Error ? e.message : '未知错误'}`);
    } finally {
      setDeletingId(null);
    }
  };

  const hasAnyRenderedBlock =
    Boolean(aiSummaryNote) || noteEntries.length > 0 || Boolean(freeNotes) || highlights.length > 0;

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      {/* 顶部视图切换（渲染预览 / 卡片 / 编辑 .md）与 AI 生成富媒体笔记按钮 */}
      <div
        style={{
          height: 38,
          padding: '0 10px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: 6,
        }}
      >
        <div className="mode-switch-group" style={{ padding: 2, borderRadius: 7 }}>
          {(
            [
              { id: 'rendered', label: '渲染预览' },
              { id: 'cards', label: '摘录卡' },
              { id: 'markdown', label: '源码' },
            ] as const
          ).map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTabMode(t.id)}
              style={{
                height: 22,
                padding: '0 7px',
                borderRadius: 5,
                border: 'none',
                background: tabMode === t.id ? 'var(--accent-blue)' : 'transparent',
                color: tabMode === t.id ? '#fff' : 'var(--text-secondary)',
                fontSize: 11,
                cursor: 'pointer',
              }}
            >
              {t.label}
            </button>
          ))}
        </div>

        <button
          type="button"
          disabled={generating}
          onClick={() => void handleGenerateAiNotes()}
          title="AI 自动生成含公式、关键插图与 SVG 架构示意图的结构化笔记"
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 4,
            padding: '4px 9px',
            borderRadius: 7,
            border: '1px solid var(--border-strong)',
            background: 'var(--bg-input)',
            color: 'var(--text-primary)',
            fontSize: 11.5,
            cursor: 'pointer',
            whiteSpace: 'nowrap',
          }}
        >
          <Sparkles size={12} color="var(--accent-teal)" />
          <span>{generating ? '生成中...' : 'AI 生成笔记'}</span>
        </button>
      </div>

      {tabMode === 'markdown' ? (
        <textarea
          value={mdContent}
          onChange={(e) => void handleSaveMd(e.target.value)}
          style={{
            flex: 1,
            padding: 12,
            background: 'transparent',
            border: 'none',
            outline: 'none',
            resize: 'none',
            fontFamily: 'SF Mono, Menlo, monospace',
            fontSize: 12,
            lineHeight: 1.6,
          }}
        />
      ) : tabMode === 'rendered' ? (
        <div style={{ flex: 1, overflowY: 'auto', padding: '12px 12px 20px', display: 'flex', flexDirection: 'column', gap: 10 }}>
          {!hasAnyRenderedBlock && (
            <div style={{ textAlign: 'center', color: 'var(--text-muted)', fontSize: 12, marginTop: 40, lineHeight: 1.6 }}>
              暂无笔记内容。可点击右上角「AI 生成笔记」（自动融入公式、关键插图与 SVG 总结图），或在对话中让 AI 将解答按次写入笔记。
            </div>
          )}

          {/* 1. AI 精读结构化笔记独立分块 */}
          {aiSummaryNote && (
            <div
              data-testid="note-ai-summary-card"
              className="liquid-glass"
              style={{
                borderRadius: 13,
                padding: '10px 12px',
                borderLeft: '3px solid var(--accent-teal)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                <span style={{ fontSize: 11.5, color: 'var(--accent-teal)', fontWeight: 600 }}>AI · 精读总览笔记</span>
                <button
                  type="button"
                  data-testid="delete-ai-summary-btn"
                  className="tb-btn"
                  disabled={deletingId === '__ai_summary__'}
                  title="删除此 AI 精读总结块"
                  onClick={() => void handleDeleteEntry('__ai_summary__')}
                >
                  <Trash2 size={12} color="var(--text-muted)" />
                </button>
              </div>
              <RichMarkdown
                content={aiSummaryNote}
                onJumpCitation={(page, blockId) => onJumpPage(page, blockId)}
                onOpenImage={onOpenImage}
              />
            </div>
          )}

          {/* 2. 按次追加的对话沉淀 / AI 写入笔记分块（每条独立卡片，均支持单独删除） */}
          {noteEntries.map((entry, idx) => (
            <div
              key={entry.id}
              data-testid="note-entry-card"
              className="liquid-glass"
              style={{
                borderRadius: 13,
                padding: '10px 12px',
                borderLeft: '3px solid var(--accent-blue)',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 6 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
                  <span
                    style={{
                      fontSize: 10.5,
                      fontWeight: 600,
                      color: '#60a5fa',
                      background: 'rgba(59, 130, 246, 0.14)',
                      padding: '1px 6px',
                      borderRadius: 999,
                      flexShrink: 0,
                    }}
                  >
                    #{idx + 1}
                  </span>
                  <span
                    style={{
                      fontSize: 12.5,
                      fontWeight: 600,
                      color: 'var(--text-primary)',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                    title={entry.title}
                  >
                    {entry.title}
                  </span>
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, flexShrink: 0 }}>
                  {entry.created_at && (
                    <span style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>{formatNoteTime(entry.created_at)}</span>
                  )}
                  <button
                    type="button"
                    data-testid="delete-note-entry-btn"
                    className="tb-btn"
                    disabled={deletingId === entry.id}
                    title="删除这条笔记"
                    onClick={() => void handleDeleteEntry(entry.id)}
                  >
                    <Trash2 size={12} color="var(--text-muted)" />
                  </button>
                </div>
              </div>
              <RichMarkdown
                content={entry.content}
                onJumpCitation={(page, blockId) => onJumpPage(page, blockId)}
                onOpenImage={onOpenImage}
              />
            </div>
          ))}

          {/* 3. 手写自由笔记区块 */}
          {freeNotes && (
            <div className="liquid-glass" style={{ borderRadius: 13, padding: '10px 12px' }}>
              <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', fontWeight: 600, marginBottom: 6 }}>
                自由随笔
              </div>
              <RichMarkdown
                content={freeNotes}
                onJumpCitation={(page, blockId) => onJumpPage(page, blockId)}
                onOpenImage={onOpenImage}
              />
            </div>
          )}

          {/* 4. 高亮摘录独立卡片 */}
          {highlights.map((hl) => (
            <div
              key={hl.id}
              onClick={() => onJumpPage(hl.page_num, hl.block_id)}
              className="liquid-glass"
              style={{
                borderRadius: 12,
                borderLeft: `3px solid ${HL_BORDER[hl.color] || '#f59e0b'}`,
                padding: '9px 11px',
                cursor: 'pointer',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>第 {hl.page_num} 页 · 高亮摘录</span>
                <button
                  type="button"
                  className="tb-btn"
                  title="取消高亮"
                  onClick={(e) => {
                    e.stopPropagation();
                    void onDeleteHighlight(hl.id);
                  }}
                >
                  <Trash2 size={12} color="var(--text-muted)" />
                </button>
              </div>
              <div style={{ fontSize: 12.5, lineHeight: 1.55 }}>{hl.selected_text}</div>
              {hl.note_text && (
                <div style={{ fontSize: 12, color: 'var(--accent-teal)', marginTop: 6 }}>批注：{hl.note_text}</div>
              )}
            </div>
          ))}
        </div>
      ) : (
        <div style={{ flex: 1, overflowY: 'auto', padding: 12, display: 'flex', flexDirection: 'column', gap: 12 }}>
          {aiSummaryNote && (
            <div
              className="liquid-glass"
              style={{
                borderRadius: 10,
                borderLeft: '3px solid var(--accent-teal)',
                padding: '10px 12px',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
                <span style={{ fontSize: 11.5, color: 'var(--accent-teal)', fontWeight: 600 }}>AI · 阅读笔记</span>
                <button
                  type="button"
                  className="tb-btn"
                  onClick={() => void handleDeleteEntry('__ai_summary__')}
                  title="删除"
                >
                  <Trash2 size={12} color="var(--text-muted)" />
                </button>
              </div>
              <RichMarkdown
                content={aiSummaryNote}
                style={{ fontSize: 12.5, lineHeight: 1.62 }}
                onJumpCitation={(page, blockId) => onJumpPage(page, blockId)}
                onOpenImage={onOpenImage}
              />
            </div>
          )}

          {highlights.map((hl) => (
            <div
              key={hl.id}
              onClick={() => onJumpPage(hl.page_num, hl.block_id)}
              className="liquid-glass"
              style={{
                borderRadius: 10,
                borderLeft: `3px solid ${HL_BORDER[hl.color] || '#f59e0b'}`,
                padding: '9px 11px',
                cursor: 'pointer',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>第 {hl.page_num} 页 · 摘录</span>
                <button
                  type="button"
                  className="tb-btn"
                  onClick={(e) => {
                    e.stopPropagation();
                    void onDeleteHighlight(hl.id);
                  }}
                >
                  <Trash2 size={12} color="var(--text-muted)" />
                </button>
              </div>
              <div style={{ fontSize: 12.5, lineHeight: 1.55 }}>{hl.selected_text}</div>
              {hl.note_text && (
                <div style={{ fontSize: 12, color: 'var(--accent-teal)', marginTop: 6 }}>批注：{hl.note_text}</div>
              )}
            </div>
          ))}

          {!aiSummaryNote && highlights.length === 0 && (
            <div style={{ textAlign: 'center', color: 'var(--text-muted)', fontSize: 12, marginTop: 40 }}>
              在论文中划词高亮，或点击上方「AI 生成笔记」，所有记录将自动同步为本地 Markdown 文件。
            </div>
          )}
        </div>
      )}

      {/* 底部本地 Markdown 文件路径栏 */}
      <div
        style={{
          height: 28,
          padding: '0 10px',
          borderTop: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          fontSize: 11,
          color: 'var(--text-muted)',
        }}
      >
        <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
          {mdFilename} {saving ? '· 保存中...' : ''}
        </span>
        {isMacNativeShell() && mdPath && (
          <button
            type="button"
            className="tb-btn"
            style={{ fontSize: 11, height: 22 }}
            onClick={() => nativeRevealInFinder(mdPath)}
            title="在 Finder 中显示"
          >
            <FolderOpen size={11} />
            <span>Finder</span>
          </button>
        )}
      </div>
    </div>
  );
};
