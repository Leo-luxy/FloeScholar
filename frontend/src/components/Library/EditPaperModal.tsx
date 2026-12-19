import React, { useState } from 'react';
import { Sparkles, X } from 'lucide-react';
import type { FolderItem, Paper } from '../../types';
import { api } from '../../api/client';

interface EditPaperModalProps {
  paper: Paper;
  folders: FolderItem[];
  onClose: () => void;
  onSaved: (updated: Paper) => void;
}

export const EditPaperModal: React.FC<EditPaperModalProps> = ({ paper, folders, onClose, onSaved }) => {
  const [title, setTitle] = useState(paper.title);
  const [titleZh, setTitleZh] = useState(paper.title_zh || '');
  const [authorsText, setAuthorsText] = useState(paper.authors.join(', '));
  const [year, setYear] = useState(paper.year ? String(paper.year) : '');
  const [venue, setVenue] = useState(paper.venue || '');
  const [arxivId, setArxivId] = useState(paper.arxiv_id || '');
  const [doi, setDoi] = useState(paper.doi || '');
  const [tagsText, setTagsText] = useState(paper.tags.join(', '));
  const [folderIds, setFolderIds] = useState<string[]>(paper.folder_ids);
  const [readStatus, setReadStatus] = useState<'unread' | 'reading' | 'read'>(paper.read_status);
  const [enriching, setEnriching] = useState(false);
  const [saving, setSaving] = useState(false);
  const [tip, setTip] = useState('');

  const toggleFolder = (fid: string) => {
    setFolderIds((prev) => (prev.includes(fid) ? prev.filter((x) => x !== fid) : [...prev, fid]));
  };

  const handleEnrich = async () => {
    setEnriching(true);
    setTip('');
    try {
      const res = await api.enrichPaper(paper.id);
      if (res.ok && res.paper) {
        setTitle(res.paper.title);
        setAuthorsText(res.paper.authors.join(', '));
        setYear(res.paper.year ? String(res.paper.year) : '');
        setVenue(res.paper.venue || '');
        setArxivId(res.paper.arxiv_id || '');
        setDoi(res.paper.doi || '');
        setTip(res.message || '已完成真实标题与公开文献元数据校验');
      } else {
        setTip(res.message || '未找到匹配元数据');
      }
    } catch (e) {
      setTip(e instanceof Error ? e.message : '补全失败');
    } finally {
      setEnriching(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    try {
      const res = await api.updatePaper(paper.id, {
        title: title.trim() || paper.title,
        title_zh: titleZh.trim(),
        authors: authorsText.split(',').map((s) => s.trim()).filter(Boolean),
        year: year.trim() ? parseInt(year.trim(), 10) : null,
        venue: venue.trim(),
        arxiv_id: arxivId.trim(),
        doi: doi.trim(),
        tags: tagsText.split(',').map((s) => s.trim()).filter(Boolean),
        folder_ids: folderIds,
        read_status: readStatus,
      });
      onSaved(res.paper);
      onClose();
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: 540,
          maxWidth: '92vw',
          maxHeight: '88vh',
          overflowY: 'auto',
          background: 'var(--bg-surface)',
          border: '1px solid var(--border-strong)',
          borderRadius: 12,
          boxShadow: 'var(--shadow-modal)',
          padding: 18,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 14 }}>
          <h3 style={{ margin: 0, fontSize: 15 }}>编辑论文信息与归类</h3>
          <button type="button" className="tb-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          <label style={labelStyle}>
            <span>论文标题</span>
            <input value={title} onChange={(e) => setTitle(e.target.value)} style={inputStyle} />
          </label>

          <label style={labelStyle}>
            <span>中文译名（可选）</span>
            <input value={titleZh} onChange={(e) => setTitleZh(e.target.value)} style={inputStyle} />
          </label>

          <label style={labelStyle}>
            <span>作者（逗号分隔）</span>
            <input value={authorsText} onChange={(e) => setAuthorsText(e.target.value)} style={inputStyle} />
          </label>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 10 }}>
            <label style={labelStyle}>
              <span>年份</span>
              <input value={year} onChange={(e) => setYear(e.target.value)} style={inputStyle} />
            </label>
            <label style={labelStyle}>
              <span>期刊/会议</span>
              <input value={venue} onChange={(e) => setVenue(e.target.value)} style={inputStyle} />
            </label>
            <label style={labelStyle}>
              <span>阅读状态</span>
              <select
                value={readStatus}
                onChange={(e) => setReadStatus(e.target.value as 'unread' | 'reading' | 'read')}
                style={inputStyle}
              >
                <option value="unread">待读</option>
                <option value="reading">在读</option>
                <option value="read">已读</option>
              </select>
            </label>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 10 }}>
            <label style={labelStyle}>
              <span>arXiv ID</span>
              <input value={arxivId} onChange={(e) => setArxivId(e.target.value)} style={inputStyle} />
            </label>
            <label style={labelStyle}>
              <span>DOI</span>
              <input value={doi} onChange={(e) => setDoi(e.target.value)} style={inputStyle} />
            </label>
          </div>

          <label style={labelStyle}>
            <span>标签（逗号分隔）</span>
            <input value={tagsText} onChange={(e) => setTagsText(e.target.value)} placeholder="LLM, Agents, RAG" style={inputStyle} />
          </label>

          <div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 6 }}>归属文件夹（支持多选）</div>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {folders.length === 0 && (
                <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>暂无自定义文件夹，可在侧栏新建</span>
              )}
              {folders.map((f) => {
                const checked = folderIds.includes(f.id);
                return (
                  <button
                    key={f.id}
                    type="button"
                    onClick={() => toggleFolder(f.id)}
                    style={{
                      padding: '4px 10px',
                      borderRadius: 6,
                      fontSize: 12,
                      cursor: 'pointer',
                      background: checked ? 'rgba(37, 99, 235, 0.22)' : 'var(--bg-input)',
                      border: checked ? '1px solid var(--accent-blue)' : '1px solid var(--border-subtle)',
                      color: checked ? '#93c5fd' : 'var(--text-secondary)',
                    }}
                  >
                    {f.name}
                  </button>
                );
              })}
            </div>
          </div>

          {tip && <div style={{ fontSize: 12, color: 'var(--accent-teal)' }}>{tip}</div>}

          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 6 }}>
            <button
              type="button"
              onClick={() => void handleEnrich()}
              disabled={enriching}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                padding: '6px 12px',
                borderRadius: 7,
                border: '1px solid var(--border-strong)',
                background: 'var(--bg-input)',
                cursor: 'pointer',
                fontSize: 12.5,
              }}
            >
              <Sparkles size={13} color="var(--accent-teal)" />
              <span>{enriching ? '校验检索中...' : '重新校验并补齐信息'}</span>
            </button>

            <div style={{ display: 'flex', gap: 8 }}>
              <button
                type="button"
                onClick={onClose}
                style={{
                  padding: '6px 14px',
                  borderRadius: 7,
                  border: '1px solid var(--border-subtle)',
                  background: 'transparent',
                  cursor: 'pointer',
                }}
              >
                取消
              </button>
              <button
                type="button"
                onClick={() => void handleSave()}
                disabled={saving}
                style={{
                  padding: '6px 16px',
                  borderRadius: 7,
                  border: 'none',
                  background: 'var(--accent-blue)',
                  color: '#fff',
                  fontWeight: 500,
                  cursor: 'pointer',
                }}
              >
                {saving ? '保存中...' : '保存'}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

const labelStyle: React.CSSProperties = {
  display: 'flex',
  flexDirection: 'column',
  gap: 5,
  fontSize: 12,
  color: 'var(--text-secondary)',
};

const inputStyle: React.CSSProperties = {
  height: 32,
  padding: '0 10px',
  borderRadius: 7,
  background: 'var(--bg-input)',
  border: '1px solid var(--border-subtle)',
  color: 'var(--text-primary)',
  fontSize: 13,
  outline: 'none',
};
