import React, { useState } from 'react';
import {
  CheckSquare,
  ExternalLink,
  Folder,
  FolderInput,
  FolderOpen,
  Pencil,
  Pin,
  Square,
  Star,
  Trash2,
} from 'lucide-react';
import type { FolderItem, Paper } from '../../types';
import { isMacNativeShell, nativeOpenNewWindow, nativeRevealInFinder } from '../../api/client';

interface PaperCardProps {
  paper: Paper;
  folders: FolderItem[];
  viewMode: 'grid' | 'list';
  selectedForCompare: boolean;
  onToggleSelectCompare: (paperId: string) => void;
  onOpen: (paperId: string) => void;
  onEdit: (paper: Paper) => void;
  onMoveFolder: (paperId: string, folderId: string) => void;
  onTogglePin: (paper: Paper) => void;
  onDelete: (paperId: string) => void;
}

export const PaperCard: React.FC<PaperCardProps> = ({
  paper,
  folders,
  viewMode,
  selectedForCompare,
  onToggleSelectCompare,
  onOpen,
  onEdit,
  onMoveFolder,
  onTogglePin,
  onDelete,
}) => {
  const [menuPos, setMenuPos] = useState<{ x: number; y: number } | null>(null);

  const transRatio =
    paper.total_translatable_blocks > 0
      ? Math.round((paper.translated_blocks / paper.total_translatable_blocks) * 100)
      : 0;
  const transLabel =
    paper.translation_status === 'done' || transRatio >= 99
      ? '已译'
      : transRatio > 0
      ? `译 ${transRatio}%`
      : '';

  const readLabel =
    paper.read_status === 'read'
      ? '已读'
      : paper.read_status === 'reading'
      ? `在读 ${Math.round(paper.read_progress)}%`
      : '待读';

  const paperFolders = folders.filter((f) => paper.folder_ids.includes(f.id));
  const folderNameSet = new Set(paperFolders.map((f) => f.name.trim().toLowerCase()));
  const distinctTags = paper.tags.filter((t) => !folderNameSet.has(t.trim().toLowerCase()));
  const authorsLine = paper.authors.length > 0 ? paper.authors.slice(0, 2).join(', ') : '本地文献';

  const renderContextMenu = () => {
    if (!menuPos) return null;
    return (
      <div
        onClick={(e) => e.stopPropagation()}
        onMouseLeave={() => setMenuPos(null)}
        style={{
          position: 'fixed',
          top: menuPos.y,
          left: menuPos.x,
          zIndex: 950,
          width: 200,
          background: 'var(--bg-elevated)',
          border: '1px solid var(--border-strong)',
          borderRadius: 9,
          boxShadow: 'var(--shadow-popover)',
          padding: 5,
        }}
      >
        <button
          type="button"
          style={ctxItemStyle}
          onClick={() => {
            setMenuPos(null);
            onOpen(paper.id);
          }}
        >
          <span>打开阅读</span>
        </button>
        <button
          type="button"
          style={ctxItemStyle}
          onClick={() => {
            setMenuPos(null);
            nativeOpenNewWindow(paper.id);
          }}
        >
          <ExternalLink size={13} />
          <span>在新窗口中打开</span>
        </button>
        <button
          type="button"
          style={ctxItemStyle}
          onClick={() => {
            setMenuPos(null);
            onEdit(paper);
          }}
        >
          <Pencil size={13} />
          <span>编辑信息与归类</span>
        </button>
        <button
          type="button"
          style={ctxItemStyle}
          onClick={() => {
            setMenuPos(null);
            onTogglePin(paper);
          }}
        >
          <Pin size={13} />
          <span>{paper.is_pinned ? '取消置顶' : '置顶论文'}</span>
        </button>

        {folders.length > 0 && (
          <div style={{ borderTop: '1px solid var(--border-subtle)', margin: '4px 0', paddingTop: 4 }}>
            <div style={{ fontSize: 11, color: 'var(--text-muted)', padding: '2px 8px' }}>移入文件夹</div>
            {folders.slice(0, 6).map((f) => (
              <button
                key={f.id}
                type="button"
                style={ctxItemStyle}
                onClick={() => {
                  setMenuPos(null);
                  onMoveFolder(paper.id, f.id);
                }}
              >
                <FolderInput size={12} color={f.color} />
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {f.name}
                </span>
              </button>
            ))}
          </div>
        )}

        {isMacNativeShell() && (
          <button
            type="button"
            style={ctxItemStyle}
            onClick={() => {
              setMenuPos(null);
              nativeRevealInFinder(paper.pdf_path);
            }}
          >
            <FolderOpen size={13} />
            <span>在访达中显示 PDF</span>
          </button>
        )}

        <div style={{ borderTop: '1px solid var(--border-subtle)', margin: '4px 0', paddingTop: 4 }}>
          <button
            type="button"
            style={{ ...ctxItemStyle, color: '#f87171' }}
            onClick={() => {
              setMenuPos(null);
              onDelete(paper.id);
            }}
          >
            <Trash2 size={13} />
            <span>移出论文库</span>
          </button>
        </div>
      </div>
    );
  };

  if (viewMode === 'list') {
    return (
      <>
        <div
          draggable
          onDragStart={(e) => e.dataTransfer.setData('text/paper-id', paper.id)}
          onClick={() => onOpen(paper.id)}
          onContextMenu={(e) => {
            e.preventDefault();
            setMenuPos({ x: e.clientX, y: e.clientY });
          }}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            padding: '10px 14px',
            background: 'var(--bg-surface)',
            border: selectedForCompare ? '1px solid var(--accent-blue)' : '1px solid var(--border-subtle)',
            borderRadius: 9,
            cursor: 'pointer',
          }}
        >
          <span
            onClick={(e) => {
              e.stopPropagation();
              onToggleSelectCompare(paper.id);
            }}
            style={{ color: selectedForCompare ? 'var(--accent-blue)' : 'var(--text-muted)', display: 'inline-flex' }}
          >
            {selectedForCompare ? <CheckSquare size={15} /> : <Square size={15} />}
          </span>
          <div style={{ flex: 1, minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              {paper.is_pinned && <Pin size={12} color="var(--accent-blue)" />}
              <span style={{ fontWeight: 600, fontSize: 13.5, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {paper.title}
              </span>
            </div>
            <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>
              {paper.source} · {paper.year || '未知年份'} · {authorsLine}
            </div>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}>
            {paperFolders.map((f) => (
              <span
                key={f.id}
                style={{
                  fontSize: 11,
                  padding: '2px 7px',
                  borderRadius: 5,
                  background: `${f.color}18`,
                  color: f.color,
                  border: `1px solid ${f.color}44`,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 4,
                }}
              >
                <Folder size={10} style={{ flexShrink: 0 }} />
                <span>{f.name}</span>
              </span>
            ))}
            {distinctTags.slice(0, 2).map((t) => (
              <span
                key={t}
                style={{
                  fontSize: 11,
                  padding: '2px 6px',
                  borderRadius: 5,
                  background: 'var(--tag-bg)',
                  border: '1px solid var(--tag-border)',
                  color: 'var(--tag-text)',
                }}
              >
                <span style={{ color: 'var(--tag-hash)', marginRight: 1 }}>#</span>
                {t}
              </span>
            ))}
            <span style={{ fontSize: 11, color: paper.read_status === 'reading' ? 'var(--accent-blue)' : 'var(--text-secondary)' }}>
              {readLabel}
            </span>
            {transLabel && (
              <span
                style={{
                  fontSize: 11,
                  padding: '2px 6px',
                  borderRadius: 4,
                  background: 'var(--accent-teal-bg)',
                  color: 'var(--accent-teal)',
                }}
              >
                {transLabel}
              </span>
            )}
          </div>
        </div>
        {renderContextMenu()}
      </>
    );
  }

  return (
    <>
      <div
        className={`paper-card ${selectedForCompare ? 'selected' : ''}`}
        draggable
        onDragStart={(e) => e.dataTransfer.setData('text/paper-id', paper.id)}
        onClick={() => onOpen(paper.id)}
        onContextMenu={(e) => {
          e.preventDefault();
          setMenuPos({ x: e.clientX, y: e.clientY });
        }}
      >
        {/* 顶部来源与年份 + 多选/置顶 */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
          <span style={{ fontSize: 10.5, letterSpacing: '0.03em', color: 'var(--text-muted)', fontWeight: 500 }}>
            {paper.source} · {paper.year || 'PDF'}
          </span>
          <span
            onClick={(e) => {
              e.stopPropagation();
              onToggleSelectCompare(paper.id);
            }}
            title="选中用于比较或批量归类"
            style={{ color: selectedForCompare ? 'var(--accent-blue)' : 'var(--text-muted)', opacity: selectedForCompare ? 1 : 0.45 }}
          >
            {selectedForCompare ? <CheckSquare size={14} /> : <Square size={14} />}
          </span>
        </div>

        {/* 粗体标题 */}
        <div
          style={{
            fontSize: 13,
            fontWeight: 600,
            lineHeight: 1.35,
            height: 54,
            overflow: 'hidden',
            display: '-webkit-box',
            WebkitLineClamp: 3,
            WebkitBoxOrient: 'vertical',
            marginBottom: 8,
          }}
        >
          {paper.title}
        </div>

        {/* PDF 首页缩略图预览 */}
        <div
          style={{
            height: 112,
            borderRadius: 6,
            overflow: 'hidden',
            background: '#ffffff',
            border: '1px solid var(--border-subtle)',
            marginBottom: 9,
            display: 'flex',
            alignItems: 'flex-start',
            justifyContent: 'center',
          }}
        >
          {paper.cover_url ? (
            <img
              src={paper.cover_url}
              alt={paper.title}
              loading="lazy"
              decoding="async"
              style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'top' }}
            />
          ) : (
            <span style={{ color: '#94a3b8', fontSize: 11, marginTop: 42 }}>PDF</span>
          )}
        </div>

        {/* 作者 */}
        <div
          style={{
            fontSize: 11.5,
            color: 'var(--text-secondary)',
            whiteSpace: 'nowrap',
            overflow: 'hidden',
            textOverflow: 'ellipsis',
            marginBottom: 6,
          }}
        >
          {authorsLine}
        </div>

        {/* 状态徽章行 */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 11, marginBottom: 7 }}>
          {paper.is_pinned && <Star size={11} color="var(--accent-blue)" fill="var(--accent-blue)" />}
          <span
            style={{
              color: paper.read_status === 'reading' ? 'var(--accent-blue)' : 'var(--text-secondary)',
              fontWeight: paper.read_status === 'reading' ? 500 : 400,
            }}
          >
            {readLabel}
          </span>
          {transLabel && (
            <span
              style={{
                padding: '1px 5px',
                borderRadius: 4,
                background: 'var(--accent-teal-bg)',
                color: 'var(--accent-teal)',
                fontSize: 10.5,
              }}
            >
              {transLabel}
            </span>
          )}
        </div>

        {/* 文件夹与标签胶囊 */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginTop: 'auto' }}>
          {paperFolders.slice(0, 2).map((f) => (
            <span
              key={f.id}
              style={{
                fontSize: 10.5,
                padding: '2px 6px',
                borderRadius: 4,
                background: `${f.color}18`,
                color: f.color,
                border: `1px solid ${f.color}44`,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 3.5,
              }}
            >
              <Folder size={10} style={{ flexShrink: 0 }} />
              <span>{f.name}</span>
            </span>
          ))}
          {distinctTags.slice(0, 3).map((t) => (
            <span
              key={t}
              style={{
                fontSize: 10.5,
                padding: '2px 6px',
                borderRadius: 4,
                background: 'var(--tag-bg)',
                border: '1px solid var(--tag-border)',
                color: 'var(--tag-text)',
              }}
            >
              <span style={{ color: 'var(--tag-hash)', marginRight: 1 }}>#</span>
              {t}
            </span>
          ))}
        </div>
      </div>
      {renderContextMenu()}
    </>
  );
};

const ctxItemStyle: React.CSSProperties = {
  width: '100%',
  display: 'flex',
  alignItems: 'center',
  gap: 8,
  padding: '6px 9px',
  borderRadius: 6,
  border: 'none',
  background: 'transparent',
  color: 'var(--text-primary)',
  fontSize: 12.5,
  textAlign: 'left',
  cursor: 'pointer',
};
