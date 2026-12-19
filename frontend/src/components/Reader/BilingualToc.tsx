import React from 'react';
import { ListTree } from 'lucide-react';
import type { SectionItem } from '../../types';

interface BilingualTocProps {
  width?: number;
  paperTitle: string;
  sections: SectionItem[];
  currentPage: number;
  pageCount?: number;
  readProgress: number;
  activeBlockId: string | null;
  onSelectSection: (sec: SectionItem) => void;
}

export const BilingualToc: React.FC<BilingualTocProps> = ({
  width = 232,
  paperTitle,
  sections,
  currentPage,
  pageCount = 1,
  readProgress,
  activeBlockId,
  onSelectSection,
}) => {
  return (
    <aside
      className="glass-sidebar"
      style={{
        width,
        flexShrink: 0,
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
      }}
    >
      {/* 顶部目录标题与阅读进度 */}
      <div style={{ padding: '10px 12px 8px', borderBottom: '1px solid var(--border-subtle)' }}>
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 7 }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--text-secondary)' }}>
            <ListTree size={13} />
            <span>目录</span>
          </span>
          <span data-testid="toc-progress-label" style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>
            第 {currentPage}/{Math.max(1, pageCount)} 页 · {readProgress >= 100 ? '已读 100%' : `${Math.round(readProgress)}%`}
          </span>
        </div>
        <div style={{ height: 3, borderRadius: 2, background: 'var(--bg-input)', overflow: 'hidden' }}>
          <div
            style={{
              width: `${Math.min(100, Math.max(2, readProgress))}%`,
              height: '100%',
              background: 'var(--accent-blue)',
              transition: 'width 0.25s ease',
            }}
          />
        </div>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: '10px 8px 20px' }}>
        <div
          style={{
            fontSize: 12.5,
            fontWeight: 600,
            color: 'var(--text-primary)',
            padding: '4px 8px 10px',
            lineHeight: 1.35,
          }}
        >
          {paperTitle}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
          {sections
            .filter((sec, idx) => {
              if (idx !== 0) return true;
              const secEn = (sec.title_en || '').trim();
              const secZh = (sec.title_zh || '').trim();
              const cur = (paperTitle || '').trim();
              if (!sec.number_label && sec.page_num === 1 && (secEn === cur || secZh === cur)) {
                return false;
              }
              return true;
            })
            .map((sec, idx, arr) => {
            const nextSec = arr[idx + 1];
            const isActive =
              activeBlockId === sec.block_id ||
              (currentPage >= sec.page_num && (!nextSec || currentPage < nextSec.page_num));
            const indent = Math.max(0, (sec.level || 1) - 1) * 12;

            return (
              <button
                key={sec.id}
                type="button"
                onClick={() => onSelectSection(sec)}
                style={{
                  textAlign: 'left',
                  padding: `6px 8px 6px ${8 + indent}px`,
                  borderRadius: 7,
                  border: 'none',
                  background: isActive ? 'rgba(37, 99, 235, 0.14)' : 'transparent',
                  cursor: 'pointer',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: 2,
                }}
              >
                <span
                  style={{
                    fontSize: 12.5,
                    fontWeight: isActive ? 600 : 450,
                    color: isActive ? 'var(--popover-pos-color)' : 'var(--text-primary)',
                    lineHeight: 1.3,
                  }}
                >
                  {sec.title_zh || sec.title_en}
                </span>
                {sec.title_zh && sec.title_zh !== sec.title_en && (
                  <span
                    style={{
                      fontSize: 11,
                      color: 'var(--text-muted)',
                      overflow: 'hidden',
                      textOverflow: 'ellipsis',
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {sec.title_en}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>
    </aside>
  );
};
