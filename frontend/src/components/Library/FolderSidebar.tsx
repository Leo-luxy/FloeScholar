import React, { useState } from 'react';
import {
  ChevronDown,
  ChevronRight,
  Folder,
  FolderOpen,
  FolderPlus,
  Hash,
  Inbox,
  Pencil,
  Plus,
  Sparkles,
  Trash2,
} from 'lucide-react';
import type { FolderItem } from '../../types';

interface FolderSidebarProps {
  width?: number;
  collection: string;
  selectedFolderId: string | null;
  selectedTag: string | null;
  collectionCounts: Record<string, number>;
  folders: FolderItem[];
  unclassifiedCount: number;
  tags: Array<{ name: string; count: number }>;
  onSelectCollection: (col: string) => void;
  onSelectFolder: (fid: string | null) => void;
  onSelectTag: (tag: string | null) => void;
  onCreateFolder: (name: string, parentId: string | null, color: string) => Promise<void>;
  onRenameFolder: (id: string, name: string) => Promise<void>;
  onDeleteFolder: (id: string) => Promise<void>;
  onDropPaperToFolder: (paperId: string, folderId: string) => Promise<void>;
  onAutoOrganize?: (includeExisting: boolean) => void;
  organizingFolders?: boolean;
  onConsolidateTags?: () => void;
  consolidatingTags?: boolean;
}

const FOLDER_COLORS = ['#3b82f6', '#2dd4bf', '#f59e0b', '#a855f7', '#ec4899', '#10b981'];

export const FolderSidebar: React.FC<FolderSidebarProps> = ({
  width = 228,
  collection,
  selectedFolderId,
  selectedTag,
  collectionCounts,
  folders,
  unclassifiedCount,
  tags,
  onSelectCollection,
  onSelectFolder,
  onSelectTag,
  onCreateFolder,
  onRenameFolder,
  onDeleteFolder,
  onDropPaperToFolder,
  onAutoOrganize,
  organizingFolders = false,
  onConsolidateTags,
  consolidatingTags = false,
}) => {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [creatingParentId, setCreatingParentId] = useState<string | null | undefined>(undefined);
  const [newName, setNewName] = useState('');
  const [newColor, setNewColor] = useState(FOLDER_COLORS[0]);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameText, setRenameText] = useState('');
  const [dragOverId, setDragOverId] = useState<string | null>(null);

  const childrenByParent: Record<string, FolderItem[]> = {};
  for (const f of folders) {
    const key = f.parent_id || '__root__';
    if (!childrenByParent[key]) childrenByParent[key] = [];
    childrenByParent[key].push(f);
  }

  const submitCreate = async () => {
    const name = newName.trim();
    if (!name || creatingParentId === undefined) return;
    await onCreateFolder(name, creatingParentId, newColor);
    if (creatingParentId) {
      setExpanded((prev) => ({ ...prev, [creatingParentId]: true }));
    }
    setCreatingParentId(undefined);
    setNewName('');
  };

  const submitRename = async (id: string) => {
    const name = renameText.trim();
    if (name) {
      await onRenameFolder(id, name);
    }
    setRenamingId(null);
  };

  const renderFolderNode = (folder: FolderItem, depth: number): React.ReactNode => {
    const kids = childrenByParent[folder.id] || [];
    const isExpanded = expanded[folder.id] ?? true;
    const isActive = selectedFolderId === folder.id;
    const isDragTarget = dragOverId === folder.id;

    return (
      <div key={folder.id}>
        <div
          className="folder-row"
          onClick={() => {
            onSelectCollection('all');
            onSelectTag(null);
            onSelectFolder(folder.id);
          }}
          onDragOver={(e) => {
            if (e.dataTransfer.types.includes('text/paper-id')) {
              e.preventDefault();
              setDragOverId(folder.id);
            }
          }}
          onDragLeave={() => setDragOverId(null)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOverId(null);
            const pid = e.dataTransfer.getData('text/paper-id');
            if (pid) void onDropPaperToFolder(pid, folder.id);
          }}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 6,
            height: 30,
            paddingLeft: 10 + depth * 14,
            paddingRight: 8,
            borderRadius: 7,
            cursor: 'pointer',
            background: isDragTarget
              ? 'rgba(45, 212, 191, 0.22)'
              : isActive
              ? 'var(--bg-surface-hover)'
              : 'transparent',
            border: isDragTarget ? '1px dashed var(--accent-teal)' : '1px solid transparent',
            color: isActive ? 'var(--text-primary)' : 'var(--text-secondary)',
            fontSize: 12.5,
          }}
        >
          {kids.length > 0 ? (
            <span
              onClick={(e) => {
                e.stopPropagation();
                setExpanded((prev) => ({ ...prev, [folder.id]: !isExpanded }));
              }}
              style={{ display: 'inline-flex', opacity: 0.7 }}
            >
              {isExpanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
            </span>
          ) : (
            <span style={{ width: 12 }} />
          )}

          {isActive ? (
            <FolderOpen size={14} color={folder.color} style={{ flexShrink: 0 }} />
          ) : (
            <Folder size={14} color={folder.color} style={{ flexShrink: 0 }} />
          )}

          {renamingId === folder.id ? (
            <input
              autoFocus
              value={renameText}
              onClick={(e) => e.stopPropagation()}
              onChange={(e) => setRenameText(e.target.value)}
              onBlur={() => void submitRename(folder.id)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void submitRename(folder.id);
                if (e.key === 'Escape') setRenamingId(null);
              }}
              style={{
                flex: 1,
                minWidth: 0,
                background: 'var(--bg-input)',
                border: '1px solid var(--accent-blue)',
                borderRadius: 4,
                padding: '1px 5px',
                fontSize: 12,
                outline: 'none',
              }}
            />
          ) : (
            <span
              style={{
                flex: 1,
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              {folder.name}
            </span>
          )}

          <span className="folder-actions">
            <button
              type="button"
              title="新建子文件夹"
              onClick={(e) => {
                e.stopPropagation();
                setCreatingParentId(folder.id);
                setNewName('');
              }}
              style={miniIconBtn}
            >
              <FolderPlus size={12} />
            </button>
            <button
              type="button"
              title="重命名"
              onClick={(e) => {
                e.stopPropagation();
                setRenamingId(folder.id);
                setRenameText(folder.name);
              }}
              style={miniIconBtn}
            >
              <Pencil size={11} />
            </button>
            <button
              type="button"
              title="删除文件夹（保留文献）"
              onClick={(e) => {
                e.stopPropagation();
                void onDeleteFolder(folder.id);
              }}
              style={miniIconBtn}
            >
              <Trash2 size={11} />
            </button>
          </span>

          <span className="folder-count-badge" style={{ fontSize: 11, color: 'var(--text-muted)', minWidth: 14, textAlign: 'right' }}>
            {folder.paper_count}
          </span>
        </div>

        {creatingParentId === folder.id && renderCreateInline(depth + 1)}

        {isExpanded && kids.map((k) => renderFolderNode(k, depth + 1))}
      </div>
    );
  };

  const renderCreateInline = (depth: number) => (
    <div
      style={{
        paddingLeft: 12 + depth * 14,
        paddingRight: 8,
        paddingTop: 4,
        paddingBottom: 6,
      }}
    >
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 5,
          background: 'var(--bg-input)',
          border: '1px solid var(--accent-blue)',
          borderRadius: 6,
          padding: '3px 6px',
        }}
      >
        <input
          autoFocus
          value={newName}
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') void submitCreate();
            if (e.key === 'Escape') setCreatingParentId(undefined);
          }}
          placeholder="文件夹名称..."
          style={{
            flex: 1,
            minWidth: 0,
            background: 'transparent',
            border: 'none',
            outline: 'none',
            fontSize: 12,
          }}
        />
        <button
          type="button"
          onClick={() => void submitCreate()}
          style={{
            border: 'none',
            background: 'var(--accent-blue)',
            color: '#fff',
            borderRadius: 4,
            padding: '2px 6px',
            fontSize: 11,
            cursor: 'pointer',
          }}
        >
          确定
        </button>
      </div>
      <div style={{ display: 'flex', gap: 5, marginTop: 5 }}>
        {FOLDER_COLORS.map((c) => (
          <span
            key={c}
            onClick={() => setNewColor(c)}
            style={{
              width: 11,
              height: 11,
              borderRadius: '50%',
              background: c,
              cursor: 'pointer',
              outline: newColor === c ? '2px solid #fff' : 'none',
            }}
          />
        ))}
      </div>
    </div>
  );

  const collections = [
    { id: 'all', label: '全部', count: collectionCounts.all ?? 0 },
    { id: 'unread', label: '待读', count: collectionCounts.unread ?? 0 },
    { id: 'reading', label: '在读', count: collectionCounts.reading ?? 0 },
    { id: 'read', label: '已读', count: collectionCounts.read ?? 0 },
  ];

  return (
    <aside
      className="glass-sidebar"
      style={{
        width,
        flexShrink: 0,
        borderRight: 'none',
        display: 'flex',
        flexDirection: 'column',
        padding: '12px 8px',
        overflowY: 'auto',
      }}
    >
      {/* 合集 */}
      <div style={{ marginBottom: 16 }}>
        <div style={sectionHeaderStyle}>合集</div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {collections.map((c) => {
            const active = collection === c.id && !selectedFolderId && !selectedTag;
            return (
              <button
                key={c.id}
                type="button"
                onClick={() => {
                  onSelectFolder(null);
                  onSelectTag(null);
                  onSelectCollection(c.id);
                }}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  height: 30,
                  padding: '0 10px',
                  borderRadius: 7,
                  border: 'none',
                  background: active ? 'var(--bg-surface-hover)' : 'transparent',
                  color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
                  cursor: 'pointer',
                  fontSize: 12.5,
                  fontWeight: active ? 500 : 400,
                }}
              >
                <span>{c.label}</span>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{c.count}</span>
              </button>
            );
          })}
        </div>
      </div>

      {/* 文件夹分类 */}
      <div style={{ marginBottom: 16 }}>
        <div
          style={{
            ...sectionHeaderStyle,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <span>文件夹</span>
          <div style={{ display: 'inline-flex', alignItems: 'center', gap: 2 }}>
            {onAutoOrganize && (
              <button
                type="button"
                data-testid="sidebar-auto-organize-btn"
                disabled={organizingFolders}
                title="AI 智能整理大类/小类层级并补齐标签"
                onClick={() => onAutoOrganize(true)}
                style={{ ...miniIconBtn, color: organizingFolders ? 'var(--accent-teal)' : 'var(--text-muted)' }}
              >
                <Sparkles size={12.5} />
              </button>
            )}
            <button
              type="button"
              title="新建文件夹"
              onClick={() => {
                setCreatingParentId(null);
                setNewName('');
              }}
              style={miniIconBtn}
            >
              <Plus size={13} />
            </button>
          </div>
        </div>

        {creatingParentId === null && renderCreateInline(0)}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {(childrenByParent['__root__'] || []).map((f) => renderFolderNode(f, 0))}

          <div
            onClick={() => {
              onSelectCollection('all');
              onSelectTag(null);
              onSelectFolder('unclassified');
            }}
            style={{
              display: 'flex',
              alignItems: 'center',
              gap: 6,
              height: 30,
              padding: '0 10px',
              borderRadius: 7,
              cursor: 'pointer',
              background: selectedFolderId === 'unclassified' ? 'var(--bg-surface-hover)' : 'transparent',
              color: selectedFolderId === 'unclassified' ? 'var(--text-primary)' : 'var(--text-secondary)',
              fontSize: 12.5,
            }}
          >
            <span style={{ width: 12 }} />
            <Inbox size={13} color="var(--text-muted)" />
            <span style={{ flex: 1 }}>未分类</span>
            <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{unclassifiedCount}</span>
          </div>
        </div>
      </div>

      {/* 标签 */}
      <div>
        <div
          style={{
            ...sectionHeaderStyle,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <span>标签</span>
          {onConsolidateTags && (
            <button
              type="button"
              data-testid="sidebar-consolidate-tags-btn"
              disabled={consolidatingTags}
              title="AI 收敛精简全库共性标签"
              onClick={() => onConsolidateTags()}
              style={{ ...miniIconBtn, color: consolidatingTags ? 'var(--accent-teal)' : 'var(--text-muted)' }}
            >
              <Sparkles size={12.5} />
            </button>
          )}
        </div>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {tags.map((t) => {
            const active = selectedTag === t.name;
            return (
              <button
                key={t.name}
                type="button"
                onClick={() => {
                  onSelectCollection('all');
                  onSelectFolder(null);
                  onSelectTag(active ? null : t.name);
                }}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  height: 29,
                  padding: '0 10px',
                  borderRadius: 7,
                  border: 'none',
                  background: active ? 'var(--bg-surface-hover)' : 'transparent',
                  color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
                  cursor: 'pointer',
                  fontSize: 12.5,
                }}
              >
                <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, overflow: 'hidden' }}>
                  <Hash size={12} color="var(--text-muted)" />
                  <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {t.name}
                  </span>
                </span>
                <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>{t.count}</span>
              </button>
            );
          })}
        </div>
      </div>

      <style>{`
        .folder-row .folder-actions { display: none; align-items: center; gap: 2px; }
        .folder-row:hover .folder-actions,
        .folder-row:focus-within .folder-actions { display: inline-flex; }
        .folder-row:hover .folder-count-badge,
        .folder-row:focus-within .folder-count-badge { display: none; }
      `}</style>
    </aside>
  );
};

const sectionHeaderStyle: React.CSSProperties = {
  fontSize: 11,
  color: 'var(--text-muted)',
  padding: '0 10px 6px',
  fontWeight: 500,
};

const miniIconBtn: React.CSSProperties = {
  border: 'none',
  background: 'transparent',
  color: 'var(--text-muted)',
  cursor: 'pointer',
  padding: 2,
  borderRadius: 4,
  display: 'inline-flex',
  alignItems: 'center',
};
