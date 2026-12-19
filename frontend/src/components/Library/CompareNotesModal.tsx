import React, { useEffect, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { BookOpen, X } from 'lucide-react';
import type { Paper } from '../../types';
import { api } from '../../api/client';

interface CompareNotesModalProps {
  paperIds: string[];
  onClose: () => void;
  onOpenPaper: (paperId: string) => void;
}

export const CompareNotesModal: React.FC<CompareNotesModalProps> = ({ paperIds, onClose, onOpenPaper }) => {
  const [items, setItems] = useState<Array<{ paper: Paper; markdown_content: string; highlight_count: number }>>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api
      .compareNotes(paperIds)
      .then((res) => setItems(res.items))
      .finally(() => setLoading(false));
  }, [paperIds]);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: '92vw',
          maxWidth: 1280,
          height: '82vh',
          background: 'var(--bg-surface)',
          border: '1px solid var(--border-strong)',
          borderRadius: 12,
          boxShadow: 'var(--shadow-modal)',
          display: 'flex',
          flexDirection: 'column',
          overflow: 'hidden',
        }}
      >
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: '12px 18px',
            borderBottom: '1px solid var(--border-subtle)',
          }}
        >
          <div>
            <span style={{ fontSize: 15, fontWeight: 600 }}>比较笔记与摘要</span>
            <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 10 }}>
              共对比 {items.length} 篇文献（可在论文库勾选特定文献后再对比）
            </span>
          </div>
          <button type="button" className="tb-btn" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div style={{ flex: 1, overflowX: 'auto', padding: 16, display: 'flex', gap: 14 }}>
          {loading ? (
            <div style={{ color: 'var(--text-muted)', margin: 'auto' }}>正在加载笔记对比...</div>
          ) : items.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', margin: 'auto' }}>暂无论文笔记可对比</div>
          ) : (
            items.map((item) => (
              <div
                key={item.paper.id}
                style={{
                  minWidth: 340,
                  maxWidth: 420,
                  flex: '1 0 340px',
                  background: 'var(--bg-sidebar)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 10,
                  display: 'flex',
                  flexDirection: 'column',
                  overflow: 'hidden',
                }}
              >
                <div style={{ padding: '12px 14px', borderBottom: '1px solid var(--border-subtle)' }}>
                  <div style={{ fontWeight: 600, fontSize: 13.5, lineHeight: 1.4 }}>{item.paper.title}</div>
                  <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 4 }}>
                    {item.paper.source} · {item.paper.year || ''} · 高亮 {item.highlight_count} 处
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      onOpenPaper(item.paper.id);
                      onClose();
                    }}
                    style={{
                      marginTop: 8,
                      display: 'inline-flex',
                      alignItems: 'center',
                      gap: 5,
                      padding: '3px 9px',
                      borderRadius: 5,
                      border: '1px solid var(--border-strong)',
                      background: 'var(--bg-input)',
                      fontSize: 11.5,
                      cursor: 'pointer',
                    }}
                  >
                    <BookOpen size={12} />
                    <span>打开阅读</span>
                  </button>
                </div>

                <div style={{ flex: 1, overflowY: 'auto', padding: 14, fontSize: 12.5, lineHeight: 1.65 }}>
                  {item.paper.summary && item.paper.summary.sentences?.length > 0 && (
                    <div
                      style={{
                        padding: '9px 11px',
                        borderRadius: 8,
                        background: 'var(--accent-teal-bg)',
                        border: '1px solid rgba(45, 212, 191, 0.25)',
                        marginBottom: 12,
                      }}
                    >
                      <div style={{ fontSize: 11, color: 'var(--accent-teal)', fontWeight: 600, marginBottom: 4 }}>
                        三句话摘要
                      </div>
                      {item.paper.summary.sentences.map((s, idx) => (
                        <p key={idx} style={{ margin: '4px 0' }}>
                          {s}
                        </p>
                      ))}
                    </div>
                  )}
                  <ReactMarkdown>{item.markdown_content || '_暂无笔记内容_'}</ReactMarkdown>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
