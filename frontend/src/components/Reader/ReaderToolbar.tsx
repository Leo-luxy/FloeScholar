import React from 'react';
import { motion } from 'framer-motion';
import {
  AlignJustify,
  BookOpenText,
  Columns2,
  Crop,
  FileText,
  Minus,
  Moon,
  PanelRight,
  Pencil,
  Plus,
  RefreshCw,
  Sun,
} from 'lucide-react';
import type { Paper, ReaderViewMode } from '../../types';

interface ReaderToolbarProps {
  paper: Paper;
  viewMode: ReaderViewMode;
  zoom: number;
  transScale: number;
  theme: 'light' | 'dark';
  cropMode: boolean;
  editMode: boolean;
  rightPanelOpen: boolean;
  translating: boolean;
  transProgress: { done: number; total: number } | null;
  onChangeViewMode: (m: ReaderViewMode) => void;
  onChangeZoom: (z: number) => void;
  onChangeTransScale: (s: number) => void;
  onToggleTheme: () => void;
  onToggleCropMode: () => void;
  onToggleEditMode: () => void;
  onToggleRightPanel: () => void;
  onStartTranslate: (force?: boolean) => void;
  onToggleReadStatus: () => void;
}

export const ReaderToolbar: React.FC<ReaderToolbarProps> = ({
  paper,
  viewMode,
  zoom,
  transScale,
  theme,
  cropMode,
  editMode,
  rightPanelOpen,
  translating,
  transProgress,
  onChangeViewMode,
  onChangeZoom,
  onChangeTransScale,
  onToggleTheme,
  onToggleCropMode,
  onToggleEditMode,
  onToggleRightPanel,
  onStartTranslate,
  onToggleReadStatus,
}) => {
  const total = transProgress?.total ?? paper.total_translatable_blocks;
  const done = transProgress?.done ?? paper.translated_blocks;
  const isAllTranslated = total > 0 && done >= total && !translating;

  return (
    <div className="reader-toolbar">
      {/* 左侧：4 种视图模式 + 翻译状态 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
        <div className="mode-switch-group" role="tablist" aria-label="阅读视图模式">
          {(
            [
              { id: 'reflow', icon: AlignJustify, title: '流式双语（一段原文 + 一段译文）' },
              { id: 'split', icon: Columns2, title: '原版对照（左右分栏 · 句子同步高光）' },
              { id: 'original', icon: FileText, title: '原版 PDF 视图' },
              { id: 'translated', icon: BookOpenText, title: '译文镜像视图' },
            ] as const
          ).map((m) => {
            const Icon = m.icon;
            const active = viewMode === m.id;
            return (
              <button
                key={m.id}
                type="button"
                className={`mode-icon-btn ${active ? 'active' : ''}`}
                onClick={() => onChangeViewMode(m.id)}
                title={m.title}
              >
                {active && (
                  <motion.span
                    layoutId="reader-mode-pill"
                    className="mode-active-pill"
                    transition={{ type: 'spring', stiffness: 460, damping: 34, mass: 0.7 }}
                  />
                )}
                <Icon size={14} />
              </button>
            );
          })}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 12, whiteSpace: 'nowrap' }}>
          {translating ? (
            <span style={{ color: 'var(--accent-teal)', display: 'inline-flex', alignItems: 'center', gap: 5 }}>
              <RefreshCw size={12} className="spin-icon" />
              <span>
                正在翻译 ({done}/{total} 段)...
              </span>
            </span>
          ) : isAllTranslated ? (
            <>
              <span style={{ color: 'var(--accent-teal)' }}>✓ 已全文翻译 ({total} 段)</span>
              <button
                type="button"
                onClick={() => onStartTranslate(true)}
                style={{
                  border: 'none',
                  background: 'transparent',
                  color: '#60a5fa',
                  cursor: 'pointer',
                  fontSize: 12,
                  padding: '2px 4px',
                }}
              >
                重译
              </button>
            </>
          ) : (
            <button
              type="button"
              onClick={() => onStartTranslate(false)}
              style={{
                height: 26,
                padding: '0 10px',
                borderRadius: 6,
                border: '1px solid rgba(45, 212, 191, 0.35)',
                background: 'var(--accent-teal-bg)',
                color: 'var(--accent-teal)',
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              {done > 0 ? `继续翻译 (${done}/${total})` : '翻译全文'}
            </button>
          )}

          <button
            type="button"
            onClick={onToggleReadStatus}
            title="点击切换已读 / 在读状态"
            style={{
              height: 22,
              padding: '0 8px',
              borderRadius: 11,
              border: '1px solid var(--border-subtle)',
              background: paper.read_status === 'read' ? 'rgba(52, 211, 153, 0.14)' : 'var(--bg-input)',
              color: paper.read_status === 'read' ? '#34d399' : 'var(--text-secondary)',
              fontSize: 11,
              cursor: 'pointer',
            }}
          >
            {paper.read_status === 'read'
              ? '✓ 已读'
              : `阅读 ${Math.round(paper.read_progress || 0)}%`}
          </button>
        </div>
      </div>

      {/* 右侧：译文比例、页面缩放、页面底色、框选截图、轻编辑、全屏、右侧栏 */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexShrink: 0 }}>
        {viewMode === 'reflow' && (
          <button
            type="button"
            className={`tb-btn ${editMode ? 'active' : ''}`}
            onClick={onToggleEditMode}
            title="轻编辑模式（修改段落/合并/删噪）"
            style={{
              background: editMode ? 'rgba(37, 99, 235, 0.22)' : 'var(--bg-input)',
              border: '1px solid var(--border-subtle)',
              borderRadius: 7,
              height: 28,
              padding: '0 9px',
            }}
          >
            <Pencil size={12} />
            <span>{editMode ? '完成编辑' : '轻编辑'}</span>
          </button>
        )}

        <div className="toolbar-pill-group" title="译文字号比例">
          <select
            value={transScale}
            onChange={(e) => onChangeTransScale(Number(e.target.value))}
            style={{
              height: 24,
              background: 'transparent',
              border: 'none',
              fontSize: 12,
              padding: '0 6px',
              outline: 'none',
              cursor: 'pointer',
            }}
          >
            <option value={0.85}>译文 85%</option>
            <option value={0.95}>译文 95%</option>
            <option value={1}>译文 100%</option>
            <option value={1.1}>译文 110%</option>
            <option value={1.2}>译文 120%</option>
          </select>
        </div>

        <div className="toolbar-pill-group">
          <button
            type="button"
            className="tb-btn"
            onClick={() => onChangeZoom(Math.max(0.6, +(zoom - 0.1).toFixed(2)))}
            title="缩小"
          >
            <Minus size={12} />
          </button>
          <span
            onClick={() => onChangeZoom(1)}
            style={{ fontSize: 12, minWidth: 42, textAlign: 'center', cursor: 'pointer' }}
            title="点击重置 100%"
          >
            {Math.round(zoom * 100)}%
          </span>
          <button
            type="button"
            className="tb-btn"
            onClick={() => onChangeZoom(Math.min(2.0, +(zoom + 0.1).toFixed(2)))}
            title="放大"
          >
            <Plus size={12} />
          </button>
        </div>

        <div className="toolbar-pill-group">
          <button
            type="button"
            data-testid="reader-theme-toggle-btn"
            className="tb-btn"
            onClick={onToggleTheme}
            title={theme === 'dark' ? '切换为浅色模式（全局黑白风格）' : '切换为深色模式（全局黑白风格）'}
          >
            {theme === 'dark' ? <Sun size={14} /> : <Moon size={14} />}
          </button>
          <button
            type="button"
            className={`tb-btn ${cropMode ? 'active' : ''}`}
            onClick={onToggleCropMode}
            title="框选批注：拖拽圈选图表/公式/段落，一键加入 AI 上下文"
          >
            <Crop size={14} />
            {cropMode && <span style={{ fontSize: 11 }}>框选中</span>}
          </button>
          <button
            type="button"
            className={`tb-btn ${rightPanelOpen ? 'active' : ''}`}
            onClick={onToggleRightPanel}
            title="显示/隐藏右侧 AI 对话与笔记栏"
          >
            <PanelRight size={14} />
          </button>
        </div>
      </div>
      <style>{`
        @keyframes spin360 { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
        .spin-icon { animation: spin360 1.2s linear infinite; }
      `}</style>
    </div>
  );
};
