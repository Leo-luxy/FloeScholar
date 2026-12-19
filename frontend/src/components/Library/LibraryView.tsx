import React, { useRef, useState } from 'react';
import { FolderInput, GitCompare, LayoutGrid, List, Plus, Search, Sparkles, X } from 'lucide-react';
import type { FolderItem, Paper } from '../../types';
import { api } from '../../api/client';
import { FolderSidebar } from './FolderSidebar';
import { PaperCard } from './PaperCard';
import { EditPaperModal } from './EditPaperModal';
import { CompareNotesModal } from './CompareNotesModal';
import { SidebarResizer, usePersistedWidth } from '../Common/SidebarResizer';

interface LibraryViewProps {
  papers: Paper[];
  continueReading: Paper | null;
  collectionCounts: Record<string, number>;
  folders: FolderItem[];
  unclassifiedCount: number;
  tags: Array<{ name: string; count: number }>;
  collection: string;
  selectedFolderId: string | null;
  selectedTag: string | null;
  sortBy: string;
  searchQuery: string;
  sidebarCollapsed: boolean;
  onChangeCollection: (col: string) => void;
  onChangeFolder: (fid: string | null) => void;
  onChangeTag: (tag: string | null) => void;
  onChangeSort: (sort: string) => void;
  onChangeSearch: (q: string) => void;
  onRefreshLibrary: () => Promise<void>;
  onOpenPaper: (paperId: string) => void;
}

export const LibraryView: React.FC<LibraryViewProps> = ({
  papers,
  continueReading,
  collectionCounts,
  folders,
  unclassifiedCount,
  tags,
  collection,
  selectedFolderId,
  selectedTag,
  sortBy,
  searchQuery,
  sidebarCollapsed,
  onChangeCollection,
  onChangeFolder,
  onChangeTag,
  onChangeSort,
  onChangeSearch,
  onRefreshLibrary,
  onOpenPaper,
}) => {
  const [viewMode, setViewMode] = useState<'grid' | 'list'>('grid');
  const [editingPaper, setEditingPaper] = useState<Paper | null>(null);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const [importing, setImporting] = useState(false);
  const [importProgress, setImportProgress] = useState('');
  const [batchEnriching, setBatchEnriching] = useState(false);
  const [dragFileOver, setDragFileOver] = useState(false);
  const [organizing, setOrganizing] = useState(false);
  const [consolidatingTags, setConsolidatingTags] = useState(false);
  const [applyingOrganize, setApplyingOrganize] = useState(false);
  const [organizeIncludeExisting, setOrganizeIncludeExisting] = useState(false);
  const [organizePlan, setOrganizePlan] = useState<{
    new_folders: Array<{ temp_id: string; name: string; parent_folder_id: string | null; color: string }>;
    reparent_folders: Array<{
      folder_id: string;
      folder_name?: string;
      parent_folder_id: string;
      parent_folder_name?: string;
    }>;
    assignments: Array<{
      paper_id: string;
      paper_title: string;
      target_folder_id: string;
      target_folder_name: string;
      target_folder_path?: string;
      tags?: string[];
      reason: string;
    }>;
    model?: string;
  } | null>(null);

  const triggerAutoOrganize = async (includeExisting: boolean) => {
    if (organizing) return;
    setOrganizing(true);
    setOrganizeIncludeExisting(includeExisting);
    try {
      const res = await api.autoOrganizeUnclassified(true, undefined, includeExisting);
      if ((res.assignments || []).length === 0 && (res.reparent_folders || []).length === 0) {
        alert(res.message || '当前没有需要整理的文献或目录。');
      } else {
        setOrganizePlan({
          new_folders: res.new_folders || [],
          reparent_folders: res.reparent_folders || [],
          assignments: res.assignments || [],
          model: res.model,
        });
      }
    } catch (e) {
      alert(`AI 自动归类失败：${e instanceof Error ? e.message : '未知错误'}`);
    } finally {
      setOrganizing(false);
    }
  };
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const folderSidebarSize = usePersistedWidth('paperlist.w.folder', 228, 176, 520);

  const activeFolderObj = folders.find((f) => f.id === selectedFolderId);
  const headerTitle = selectedTag
    ? `# ${selectedTag}`
    : selectedFolderId === 'unclassified'
    ? '未分类'
    : activeFolderObj
    ? activeFolderObj.name
    : collection === 'unread'
    ? '待读'
    : collection === 'reading'
    ? '在读'
    : collection === 'read'
    ? '已读'
    : '论文库';

  const handleImportFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const pdfFiles = Array.from(fileList).filter((f) => f.name.toLowerCase().endsWith('.pdf'));
    if (pdfFiles.length === 0) {
      alert('未检测到有效的 .pdf 文件。');
      return;
    }
    setImporting(true);
    const targetFolder = selectedFolderId && selectedFolderId !== 'unclassified' ? selectedFolderId : null;
    let lastPaper: Paper | null = null;
    const failedNames: string[] = [];

    try {
      for (let idx = 0; idx < pdfFiles.length; idx++) {
        const f = pdfFiles[idx];
        setImportProgress(`${idx + 1}/${pdfFiles.length}`);
        try {
          const res = await api.importPdfFile(f, targetFolder);
          lastPaper = res.paper;
          await onRefreshLibrary();
        } catch (err) {
          failedNames.push(`${f.name}（${err instanceof Error ? err.message : '解析失败'}）`);
        }
      }
      if (lastPaper && pdfFiles.length === 1 && failedNames.length === 0) {
        onOpenPaper(lastPaper.id);
      } else if (failedNames.length > 0) {
        alert(`已完成批量导入，但以下文件导入失败：\n${failedNames.join('\n')}`);
      }
    } finally {
      setImporting(false);
      setImportProgress('');
    }
  };

  const handleBatchEnrich = async () => {
    if (selectedIds.length === 0 || batchEnriching) return;
    setBatchEnriching(true);
    let okCnt = 0;
    try {
      for (const pid of selectedIds) {
        try {
          const res = await api.enrichPaper(pid);
          if (res.ok) okCnt++;
        } catch {
          /* ignore single failure */
        }
      }
      await onRefreshLibrary();
      setSelectedIds([]);
      alert(`已对选中 ${selectedIds.length} 篇文献完成校验与信息补全（成功更新 ${okCnt} 篇）。`);
    } finally {
      setBatchEnriching(false);
    }
  };

  const toggleSelect = (pid: string) => {
    setSelectedIds((prev) => (prev.includes(pid) ? prev.filter((x) => x !== pid) : [...prev, pid]));
  };

  const handleBatchMoveFolder = async (fid: string) => {
    if (!fid || selectedIds.length === 0) return;
    await Promise.all(selectedIds.map((pid) => api.movePaperFolders(pid, [fid], 'add')));
    setSelectedIds([]);
    await onRefreshLibrary();
  };

  return (
    <div style={{ flex: 1, display: 'flex', minWidth: 0, minHeight: 0 }}>
      {!sidebarCollapsed && (
        <>
          <FolderSidebar
            width={folderSidebarSize.width}
            collection={collection}
          selectedFolderId={selectedFolderId}
          selectedTag={selectedTag}
          collectionCounts={collectionCounts}
          folders={folders}
          unclassifiedCount={unclassifiedCount}
          tags={tags}
          onSelectCollection={onChangeCollection}
          onSelectFolder={onChangeFolder}
          onSelectTag={onChangeTag}
          onCreateFolder={async (name, parentId, color) => {
            await api.createFolder(name, parentId, color);
            await onRefreshLibrary();
          }}
          onRenameFolder={async (id, name) => {
            await api.updateFolder(id, { name });
            await onRefreshLibrary();
          }}
          onDeleteFolder={async (id) => {
            await api.deleteFolder(id);
            if (selectedFolderId === id) onChangeFolder(null);
            await onRefreshLibrary();
          }}
          onDropPaperToFolder={async (paperId, folderId) => {
            await api.movePaperFolders(paperId, [folderId], 'replace');
            await onRefreshLibrary();
          }}
          onAutoOrganize={(inc) => void triggerAutoOrganize(inc)}
          organizingFolders={organizing}
          onConsolidateTags={() => {
            if (consolidatingTags) return;
            setConsolidatingTags(true);
            void api
              .consolidateLibraryTags()
              .then(async () => {
                onChangeTag(null);
                await onRefreshLibrary();
              })
              .catch((e) => {
                alert(`标签整理失败：${e instanceof Error ? e.message : '未知错误'}`);
              })
              .finally(() => setConsolidatingTags(false));
          }}
          consolidatingTags={consolidatingTags}
        />
          <SidebarResizer
            direction="left"
            currentWidth={folderSidebarSize.width}
            onChangeWidth={folderSidebarSize.updateWidth}
            onResetWidth={folderSidebarSize.resetWidth}
          />
        </>
      )}

      <main
        style={{
          flex: 1,
          minWidth: 0,
          background: 'transparent',
          overflowY: 'auto',
          padding: '18px 26px 32px',
          position: 'relative',
        }}
        onDragOver={(e) => {
          if (e.dataTransfer.types.includes('Files')) {
            e.preventDefault();
            setDragFileOver(true);
          }
        }}
        onDragLeave={() => setDragFileOver(false)}
        onDrop={(e) => {
          if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
            e.preventDefault();
            setDragFileOver(false);
            void handleImportFiles(e.dataTransfer.files);
          }
        }}
      >
        {dragFileOver && (
          <div
            style={{
              position: 'fixed',
              inset: 0,
              background: 'rgba(37, 99, 235, 0.14)',
              border: '2px dashed var(--accent-blue)',
              zIndex: 800,
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: 18,
              fontWeight: 600,
              pointerEvents: 'none',
            }}
          >
            松开以导入 PDF 文献到当前论文库
          </div>
        )}

        {/* 顶部栏 */}
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: 12,
            marginBottom: 18,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'baseline', gap: 10 }}>
            <h1 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>{headerTitle}</h1>
            <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>{papers.length}</span>
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            {selectedFolderId === 'unclassified' && papers.length > 0 && (
              <button
                type="button"
                disabled={organizing}
                onClick={() => void triggerAutoOrganize(false)}
                style={{
                  height: 30,
                  padding: '0 11px',
                  borderRadius: 8,
                  background: 'var(--accent-teal-bg)',
                  border: '1px solid rgba(45, 212, 191, 0.42)',
                  color: 'var(--accent-teal)',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  fontSize: 12.5,
                  fontWeight: 500,
                  cursor: 'pointer',
                }}
              >
                <Sparkles size={13} />
                <span>{organizing ? 'AI 规划中...' : 'AI 自动归类'}</span>
              </button>
            )}

            {selectedIds.length > 0 && (
              <button
                type="button"
                disabled={batchEnriching}
                onClick={() => void handleBatchEnrich()}
                title="重新读取 PDF 首页并用公开文献库/AI 二次校验真实标题与作者"
                style={{
                  height: 30,
                  padding: '0 10px',
                  borderRadius: 7,
                  background: 'var(--bg-input)',
                  border: '1px solid var(--border-subtle)',
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  fontSize: 12,
                  cursor: batchEnriching ? 'wait' : 'pointer',
                }}
              >
                <Sparkles size={13} color="var(--accent-teal)" />
                <span>{batchEnriching ? '校验补全中...' : `补齐校验 (${selectedIds.length})`}</span>
              </button>
            )}

            {selectedIds.length > 0 && folders.length > 0 && (
              <div
                style={{
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 6,
                  padding: '0 8px',
                  height: 30,
                  borderRadius: 7,
                  background: 'var(--bg-input)',
                  border: '1px solid var(--border-subtle)',
                  fontSize: 12,
                }}
              >
                <FolderInput size={13} color="var(--accent-teal)" />
                <select
                  defaultValue=""
                  onChange={(e) => {
                    if (e.target.value) void handleBatchMoveFolder(e.target.value);
                  }}
                  style={{ background: 'transparent', border: 'none', outline: 'none', fontSize: 12 }}
                >
                  <option value="">归入文件夹 ({selectedIds.length})</option>
                  {folders.map((f) => (
                    <option key={f.id} value={f.id}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 6,
                height: 30,
                padding: '0 10px',
                borderRadius: 15,
                background: 'var(--bg-input)',
                border: '1px solid var(--border-subtle)',
                width: 195,
              }}
            >
              <Search size={13} color="var(--text-muted)" />
              <input
                value={searchQuery}
                onChange={(e) => onChangeSearch(e.target.value)}
                placeholder="搜索论文库..."
                style={{
                  flex: 1,
                  minWidth: 0,
                  background: 'transparent',
                  border: 'none',
                  outline: 'none',
                  fontSize: 12.5,
                }}
              />
            </div>

            <select
              value={sortBy}
              onChange={(e) => onChangeSort(e.target.value)}
              style={{
                height: 30,
                padding: '0 10px',
                borderRadius: 7,
                background: 'var(--bg-input)',
                border: '1px solid var(--border-subtle)',
                fontSize: 12.5,
                outline: 'none',
              }}
            >
              <option value="recent">最近打开</option>
              <option value="added">最新导入</option>
              <option value="title">按标题</option>
              <option value="progress">按阅读进度</option>
            </select>

            <div className="toolbar-pill-group">
              <button
                type="button"
                className={`tb-btn ${viewMode === 'grid' ? 'active' : ''}`}
                onClick={() => setViewMode('grid')}
              >
                <LayoutGrid size={13} />
                <span>封面</span>
              </button>
              <button
                type="button"
                className={`tb-btn ${viewMode === 'list' ? 'active' : ''}`}
                onClick={() => setViewMode('list')}
              >
                <List size={13} />
                <span>列表</span>
              </button>
            </div>

            <button
              type="button"
              onClick={() => setCompareOpen(true)}
              style={{
                height: 30,
                padding: '0 11px',
                borderRadius: 7,
                background: 'var(--bg-input)',
                border: '1px solid var(--border-subtle)',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                fontSize: 12.5,
                cursor: 'pointer',
              }}
            >
              <GitCompare size={13} />
              <span>比较笔记</span>
            </button>

            <button
              type="button"
              disabled={importing}
              onClick={() => fileInputRef.current?.click()}
              style={{
                height: 30,
                padding: '0 13px',
                borderRadius: 7,
                background: 'var(--accent-blue)',
                border: 'none',
                color: '#fff',
                fontWeight: 500,
                fontSize: 12.5,
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                cursor: 'pointer',
              }}
            >
              <Plus size={14} />
              <span>{importing ? `解析中 ${importProgress}` : '导入'}</span>
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,application/pdf"
              multiple
              style={{ display: 'none' }}
              onChange={(e) => {
                void handleImportFiles(e.target.files);
                e.target.value = '';
              }}
            />
          </div>
        </div>

        {/* 继续阅读横卡 */}
        {continueReading && !selectedFolderId && !selectedTag && collection === 'all' && !searchQuery && (
          <div style={{ marginBottom: 22 }}>
            <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginBottom: 8 }}>继续阅读</div>
            <div
              onClick={() => onOpenPaper(continueReading.id)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 12,
                padding: '10px 14px',
                minWidth: 260,
                maxWidth: 380,
                background: 'var(--bg-surface)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 9,
                cursor: 'pointer',
              }}
            >
              <div
                style={{
                  width: 34,
                  height: 44,
                  borderRadius: 4,
                  overflow: 'hidden',
                  background: '#fff',
                  border: '1px solid var(--border-subtle)',
                  flexShrink: 0,
                }}
              >
                {continueReading.cover_url && (
                  <img
                    src={continueReading.cover_url}
                    alt=""
                    style={{ width: '100%', height: '100%', objectFit: 'cover', objectPosition: 'top' }}
                  />
                )}
              </div>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div
                  style={{
                    fontWeight: 600,
                    fontSize: 13,
                    whiteSpace: 'nowrap',
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                  }}
                >
                  {continueReading.title}
                </div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>
                  {continueReading.last_section || `第 ${continueReading.last_page} 页`}
                </div>
                <div
                  style={{
                    marginTop: 6,
                    height: 3,
                    borderRadius: 2,
                    background: 'var(--bg-input)',
                    overflow: 'hidden',
                  }}
                >
                  <div
                    style={{
                      width: `${Math.max(4, Math.round(continueReading.read_progress))}%`,
                      height: '100%',
                      background: 'var(--accent-blue)',
                    }}
                  />
                </div>
              </div>
            </div>
          </div>
        )}

        {/* 论文列表区 */}
        <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginBottom: 10 }}>
          {headerTitle} ({papers.length})
        </div>

        {papers.length === 0 ? (
          <div
            style={{
              padding: '56px 20px',
              textAlign: 'center',
              color: 'var(--text-muted)',
              border: '1px dashed var(--border-subtle)',
              borderRadius: 12,
            }}
          >
            当前视图暂无论文。点击右上角「导入」选择本地 PDF，或拖拽 PDF 文件到此窗口，也可去左侧「找论文」检索下载。
          </div>
        ) : viewMode === 'grid' ? (
          <div className="paper-grid">
            {papers.map((p) => (
              <PaperCard
                key={p.id}
                paper={p}
                folders={folders}
                viewMode="grid"
                selectedForCompare={selectedIds.includes(p.id)}
                onToggleSelectCompare={toggleSelect}
                onOpen={onOpenPaper}
                onEdit={setEditingPaper}
                onMoveFolder={async (pid, fid) => {
                  await api.movePaperFolders(pid, [fid], 'replace');
                  await onRefreshLibrary();
                }}
                onTogglePin={async (paper) => {
                  await api.updatePaper(paper.id, { is_pinned: !paper.is_pinned });
                  await onRefreshLibrary();
                }}
                onDelete={async (pid) => {
                  await api.deletePaper(pid);
                  await onRefreshLibrary();
                }}
              />
            ))}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {papers.map((p) => (
              <PaperCard
                key={p.id}
                paper={p}
                folders={folders}
                viewMode="list"
                selectedForCompare={selectedIds.includes(p.id)}
                onToggleSelectCompare={toggleSelect}
                onOpen={onOpenPaper}
                onEdit={setEditingPaper}
                onMoveFolder={async (pid, fid) => {
                  await api.movePaperFolders(pid, [fid], 'replace');
                  await onRefreshLibrary();
                }}
                onTogglePin={async (paper) => {
                  await api.updatePaper(paper.id, { is_pinned: !paper.is_pinned });
                  await onRefreshLibrary();
                }}
                onDelete={async (pid) => {
                  await api.deletePaper(pid);
                  await onRefreshLibrary();
                }}
              />
            ))}
          </div>
        )}

        {editingPaper && (
          <EditPaperModal
            paper={editingPaper}
            folders={folders}
            onClose={() => setEditingPaper(null)}
            onSaved={() => void onRefreshLibrary()}
          />
        )}

        {compareOpen && (
          <CompareNotesModal
            paperIds={selectedIds}
            onClose={() => setCompareOpen(false)}
            onOpenPaper={onOpenPaper}
          />
        )}

        {organizePlan && (
          <div className="modal-backdrop" onClick={() => setOrganizePlan(null)}>
            <div
              className="liquid-glass-heavy"
              onClick={(e) => e.stopPropagation()}
              style={{
                width: 560,
                maxWidth: '92vw',
                maxHeight: '80vh',
                borderRadius: 16,
                padding: '18px 20px',
                display: 'flex',
                flexDirection: 'column',
                gap: 12,
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 7, fontSize: 15, fontWeight: 600 }}>
                  <Sparkles size={15} color="var(--accent-teal)" />
                  <span>{organizeIncludeExisting ? 'AI 学科大类 / 小类层级整理方案' : 'AI 未分类文献自动归类方案'}</span>
                </div>
                <button type="button" className="tb-btn" onClick={() => setOrganizePlan(null)}>
                  <X size={14} />
                </button>
              </div>

              <div style={{ overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10 }}>
                {organizePlan.new_folders.length > 0 && (
                  <div className="liquid-pill" style={{ borderRadius: 10, padding: '10px 12px' }}>
                    <div style={{ fontSize: 12, color: 'var(--accent-teal)', fontWeight: 600, marginBottom: 6 }}>
                      将新建文件夹 / 子文件夹（{organizePlan.new_folders.length} 个）
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                      {organizePlan.new_folders.map((nf) => {
                        const parentName = nf.parent_folder_id
                          ? folders.find((f) => f.id === nf.parent_folder_id)?.name ||
                            organizePlan.new_folders.find((cand) => cand.temp_id === nf.parent_folder_id)?.name
                          : null;
                        return (
                          <span
                            key={nf.temp_id}
                            className="liquid-glass"
                            style={{ padding: '3px 9px', borderRadius: 999, fontSize: 12, display: 'inline-flex', alignItems: 'center', gap: 5 }}
                          >
                            <span style={{ width: 8, height: 8, borderRadius: '50%', background: nf.color || '#2dd4bf' }} />
                            <span>{parentName ? `${parentName} / ${nf.name}` : `${nf.name}（一级大类）`}</span>
                          </span>
                        );
                      })}
                    </div>
                  </div>
                )}

                {organizePlan.reparent_folders.length > 0 && (
                  <div className="liquid-pill" style={{ borderRadius: 10, padding: '10px 12px' }}>
                    <div style={{ fontSize: 12, color: '#60a5fa', fontWeight: 600, marginBottom: 6 }}>
                      将现有扁平目录归入对应大类（{organizePlan.reparent_folders.length} 个）
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                      {organizePlan.reparent_folders.map((rp) => (
                        <span
                          key={rp.folder_id}
                          className="liquid-glass"
                          style={{ padding: '3px 9px', borderRadius: 999, fontSize: 12 }}
                        >
                          {rp.folder_name || rp.folder_id} → {rp.parent_folder_name || rp.parent_folder_id}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
                  {organizePlan.assignments.map((a) => (
                    <div
                      key={a.paper_id}
                      className="liquid-pill"
                      style={{ borderRadius: 9, padding: '8px 11px', fontSize: 12.5 }}
                    >
                      <div style={{ fontWeight: 500, marginBottom: 3 }}>{a.paper_title}</div>
                      <div style={{ display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 6, fontSize: 11.5, color: 'var(--text-secondary)' }}>
                        <span style={{ color: '#60a5fa', fontWeight: 600 }}>→ {a.target_folder_path || a.target_folder_name}</span>
                        {a.tags?.map((t) => (
                          <span
                            key={t}
                            style={{
                              fontSize: 10.5,
                              padding: '1px 6px',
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
                        {a.reason && <span style={{ color: 'var(--text-muted)' }}>· {a.reason}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, paddingTop: 6, borderTop: '1px solid var(--border-subtle)' }}>
                <button
                  type="button"
                  onClick={() => setOrganizePlan(null)}
                  style={{ height: 31, padding: '0 13px', borderRadius: 8, border: '1px solid var(--border-subtle)', background: 'transparent', cursor: 'pointer', fontSize: 12.5 }}
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={applyingOrganize}
                  onClick={async () => {
                    setApplyingOrganize(true);
                    try {
                      await api.autoOrganizeUnclassified(false, organizePlan, organizeIncludeExisting);
                      setOrganizePlan(null);
                      await onRefreshLibrary();
                    } finally {
                      setApplyingOrganize(false);
                    }
                  }}
                  style={{ height: 31, padding: '0 15px', borderRadius: 8, border: 'none', background: 'var(--accent-blue)', color: '#fff', fontWeight: 500, cursor: 'pointer', fontSize: 12.5 }}
                >
                  {applyingOrganize ? '执行中...' : '确认执行归类'}
                </button>
              </div>
            </div>
          </div>
        )}
      </main>
    </div>
  );
};
