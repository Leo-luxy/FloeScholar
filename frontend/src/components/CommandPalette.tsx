import React, { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import { BookOpen, Folder, Search, Sparkles, X } from 'lucide-react';
import type { FolderItem, Paper, SectionItem } from '../types';
import { api } from '../api/client';
import { RichMarkdown } from './Common/RichMarkdown';
import { LiquidSurface } from './Common/LiquidSurface';

interface CommandPaletteProps {
  open: boolean;
  papers: Paper[];
  folders: FolderItem[];
  activePaperId: string | null;
  sections: SectionItem[];
  onClose: () => void;
  onOpenPaper: (paperId: string) => void;
  onSelectFolder: (folderId: string) => void;
  onJumpSection: (sec: SectionItem) => void;
  onOpenSettings: () => void;
}

type PaletteNavItem =
  | { kind: 'section'; key: string; sec: SectionItem }
  | { kind: 'folder'; key: string; folder: FolderItem }
  | { kind: 'paper'; key: string; paper: Paper };

export const CommandPalette: React.FC<CommandPaletteProps> = ({
  open,
  papers,
  folders,
  activePaperId,
  sections,
  onClose,
  onOpenPaper,
  onSelectFolder,
  onJumpSection,
  onOpenSettings,
}) => {
  const [query, setQuery] = useState('');
  const [aiAnswer, setAiAnswer] = useState('');
  const [asking, setAsking] = useState(false);
  const [selectedIdx, setSelectedIdx] = useState(0);

  useEffect(() => {
    if (open) {
      setQuery('');
      setAiAnswer('');
      setSelectedIdx(0);
    }
  }, [open]);

  const q = query.trim().toLowerCase();

  const matchedPapers = useMemo(() => {
    return papers
      .filter((p) => {
        if (!q) return true;
        const authorsText = Array.isArray(p.authors) ? p.authors.join(' ') : '';
        const tagsText = Array.isArray(p.tags) ? p.tags.join(' ') : '';
        const haystack = `${p.title} ${p.title_zh || ''} ${authorsText} ${p.abstract || ''} ${tagsText} ${p.venue || ''} ${p.year || ''}`.toLowerCase();
        return haystack.includes(q);
      })
      .slice(0, 8);
  }, [papers, q]);

  const matchedFolders = useMemo(
    () => folders.filter((f) => !q || f.name.toLowerCase().includes(q)).slice(0, 4),
    [folders, q]
  );

  const matchedSections = useMemo(
    () =>
      q
        ? sections.filter((s) => `${s.number_label} ${s.title_en} ${s.title_zh}`.toLowerCase().includes(q)).slice(0, 5)
        : [],
    [sections, q]
  );

  // 将所有本地匹配结果按展示顺序汇总，便于键盘上下键与回车直达
  const navItems: PaletteNavItem[] = useMemo(() => {
    const list: PaletteNavItem[] = [];
    for (const sec of matchedSections) list.push({ kind: 'section', key: `sec:${sec.id}`, sec });
    for (const folder of matchedFolders) list.push({ kind: 'folder', key: `fld:${folder.id}`, folder });
    for (const paper of matchedPapers) list.push({ kind: 'paper', key: `pap:${paper.id}`, paper });
    return list;
  }, [matchedSections, matchedFolders, matchedPapers]);

  useEffect(() => {
    setSelectedIdx(0);
  }, [q]);

  if (!open) return null;

  const activateNavItem = (item: PaletteNavItem) => {
    if (item.kind === 'section') {
      onJumpSection(item.sec);
      onClose();
    } else if (item.kind === 'folder') {
      onSelectFolder(item.folder.id);
      onClose();
    } else {
      onOpenPaper(item.paper.id);
      onClose();
    }
  };

  const handleAskAi = async () => {
    if (!query.trim() || asking) return;
    setAsking(true);
    setAiAnswer('');
    try {
      const res = await api.quickAsk(query.trim(), activePaperId);
      setAiAnswer(res.answer);
    } catch (err) {
      setAiAnswer(`提问失败：${err instanceof Error ? err.message : '未知错误'}`);
    } finally {
      setAsking(false);
    }
  };

  const hasAnyLocalMatch = navItems.length > 0;
  let runningIdx = 0;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <motion.div
        initial={{ opacity: 0, scale: 0.96, y: -10 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ type: 'spring', stiffness: 460, damping: 34 }}
        onClick={(e) => e.stopPropagation()}
        style={{ width: 620, maxWidth: '92vw' }}
      >
        <LiquidSurface
          material="regular"
          look={{ rim: 0.28, lensing: 0.72, highlight: 0.34 }}
          style={{
            width: '100%',
            borderRadius: 18,
            overflow: 'hidden',
          }}
        >
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              padding: '12px 14px',
              borderBottom: '1px solid var(--border-subtle)',
            }}
          >
            <Search size={16} color="var(--text-muted)" />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  onClose();
                  return;
                }
                if (e.key === 'ArrowDown') {
                  if (navItems.length > 0) {
                    e.preventDefault();
                    setSelectedIdx((prev) => (prev + 1) % navItems.length);
                  }
                  return;
                }
                if (e.key === 'ArrowUp') {
                  if (navItems.length > 0) {
                    e.preventDefault();
                    setSelectedIdx((prev) => (prev - 1 + navItems.length) % navItems.length);
                  }
                  return;
                }
                // 回车仅执行本地匹配跳转，任何情况下都不自动触发 AI 提问
                if (e.key === 'Enter') {
                  e.preventDefault();
                  if (navItems.length > 0) {
                    const target = navItems[Math.min(selectedIdx, navItems.length - 1)];
                    if (target) activateNavItem(target);
                  }
                }
              }}
              placeholder="搜索论文、文件夹或章节（回车打开匹配项，点击「问 AI」向 AI 提问）..."
              style={{
                flex: 1,
                background: 'transparent',
                border: 'none',
                outline: 'none',
                fontSize: 13.5,
              }}
            />
            {query.trim() && (
              <button
                type="button"
                onClick={() => void handleAskAi()}
                disabled={asking}
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  padding: '5px 11px',
                  borderRadius: 999,
                  border: '1px solid rgba(96, 165, 250, 0.45)',
                  background: 'linear-gradient(135deg, rgba(59,130,246,0.92), rgba(37,99,235,0.88))',
                  color: '#fff',
                  fontSize: 12,
                  fontWeight: 500,
                  cursor: asking ? 'wait' : 'pointer',
                  flexShrink: 0,
                  boxShadow: 'inset 0 1px 0 rgba(255,255,255,0.32)',
                }}
              >
                <Sparkles size={13} />
                <span>{asking ? '思考中...' : '问 AI'}</span>
              </button>
            )}
            <button type="button" className="tb-btn" onClick={onClose}>
              <X size={15} />
            </button>
          </div>

          <div style={{ maxHeight: 430, overflowY: 'auto', padding: 10 }}>
            {aiAnswer && (
              <div
                className="chat-markdown liquid-pill"
                style={{
                  padding: '10px 13px',
                  marginBottom: 10,
                  borderRadius: 12,
                  borderColor: 'rgba(45, 212, 191, 0.35)',
                  lineHeight: 1.62,
                  fontSize: 13,
                }}
              >
                <div style={{ fontSize: 11, color: 'var(--accent-teal)', marginBottom: 4, fontWeight: 600 }}>
                  AI 快速解答
                </div>
                <RichMarkdown content={aiAnswer} />
              </div>
            )}

            {q && !hasAnyLocalMatch && !aiAnswer && (
              <div
                data-testid="palette-no-local-match"
                style={{
                  padding: '16px 14px',
                  marginBottom: 8,
                  borderRadius: 10,
                  border: '1px dashed var(--border-subtle)',
                  color: 'var(--text-secondary)',
                  fontSize: 12.5,
                  textAlign: 'center',
                  lineHeight: 1.6,
                }}
              >
                未在本地论文库找到匹配 “{query.trim()}” 的论文、文件夹或章节；如需 AI 解答，请点击右侧「问 AI」按钮。
              </div>
            )}

            {matchedSections.length > 0 && (
              <div style={{ marginBottom: 10 }}>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '4px 8px' }}>当前论文章节</div>
                {matchedSections.map((sec) => {
                  const idx = runningIdx++;
                  const active = idx === selectedIdx;
                  return (
                    <button
                      key={sec.id}
                      type="button"
                      onMouseEnter={() => setSelectedIdx(idx)}
                      onClick={() => {
                        onJumpSection(sec);
                        onClose();
                      }}
                      style={{
                        ...rowBtnStyle,
                        background: active ? 'var(--bg-surface-hover)' : 'transparent',
                        outline: active ? '1px solid var(--border-strong)' : 'none',
                      }}
                    >
                      <BookOpen size={14} color="var(--accent-teal)" />
                      <span style={{ flex: 1, textAlign: 'left' }}>
                        {sec.number_label} {sec.title_zh || sec.title_en}
                      </span>
                      <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>p.{sec.page_num}</span>
                    </button>
                  );
                })}
              </div>
            )}

            {matchedFolders.length > 0 && (
              <div style={{ marginBottom: 10 }}>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '4px 8px' }}>文件夹</div>
                {matchedFolders.map((f) => {
                  const idx = runningIdx++;
                  const active = idx === selectedIdx;
                  return (
                    <button
                      key={f.id}
                      type="button"
                      onMouseEnter={() => setSelectedIdx(idx)}
                      onClick={() => {
                        onSelectFolder(f.id);
                        onClose();
                      }}
                      style={{
                        ...rowBtnStyle,
                        background: active ? 'var(--bg-surface-hover)' : 'transparent',
                        outline: active ? '1px solid var(--border-strong)' : 'none',
                      }}
                    >
                      <Folder size={14} color={f.color} />
                      <span style={{ flex: 1, textAlign: 'left' }}>{f.name}</span>
                      <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{f.paper_count} 篇</span>
                    </button>
                  );
                })}
              </div>
            )}

            {matchedPapers.length > 0 && (
              <div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '4px 8px' }}>论文库</div>
                {matchedPapers.map((p) => {
                  const idx = runningIdx++;
                  const active = idx === selectedIdx;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onMouseEnter={() => setSelectedIdx(idx)}
                      onClick={() => {
                        onOpenPaper(p.id);
                        onClose();
                      }}
                      style={{
                        ...rowBtnStyle,
                        background: active ? 'var(--bg-surface-hover)' : 'transparent',
                        outline: active ? '1px solid var(--border-strong)' : 'none',
                      }}
                    >
                      <BookOpen size={14} color="var(--text-secondary)" />
                      <div style={{ flex: 1, textAlign: 'left', overflow: 'hidden' }}>
                        <div style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {p.title}
                        </div>
                        {p.title_zh && (
                          <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>{p.title_zh}</div>
                        )}
                      </div>
                      <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
                        {p.source} {p.year || ''}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}

            <div style={{ borderTop: '1px solid var(--border-subtle)', marginTop: 8, paddingTop: 6 }}>
              <button
                type="button"
                onClick={() => {
                  onClose();
                  onOpenSettings();
                }}
                style={rowBtnStyle}
              >
                <Sparkles size={14} color="var(--text-secondary)" />
                <span>打开设置与模型配置</span>
              </button>
            </div>
          </div>
        </LiquidSurface>
      </motion.div>
    </div>
  );
};

const rowBtnStyle: React.CSSProperties = {
  width: '100%',
  display: 'flex',
  alignItems: 'center',
  gap: 10,
  padding: '8px 10px',
  borderRadius: 7,
  border: 'none',
  background: 'transparent',
  cursor: 'pointer',
  fontSize: 13,
};
