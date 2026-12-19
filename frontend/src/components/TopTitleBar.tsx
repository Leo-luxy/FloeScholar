import React from 'react';
import { ExternalLink, Search, X } from 'lucide-react';
import type { Paper } from '../types';
import { isMacNativeShell, nativeOpenNewWindow, nativeStartWindowDrag } from '../api/client';
import { LiquidSurface } from './Common/LiquidSurface';

interface TopTitleBarProps {
  openTabs: Paper[];
  activePaperId: string | null;
  onSelectTab: (paperId: string) => void;
  onCloseTab: (paperId: string) => void;
  onOpenCommandPalette: () => void;
  onGoLibrary: () => void;
}

export const FloeScholarLogo: React.FC<{ size?: number }> = ({ size = 20 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="floeBrandIce" x1="3" y1="4" x2="21" y2="20" gradientUnits="userSpaceOnUse">
        <stop offset="0%" stopColor="#A5F3FC" />
        <stop offset="55%" stopColor="#2DD4BF" />
        <stop offset="100%" stopColor="#38BDF8" />
      </linearGradient>
    </defs>
    {/* 上层晶莹展开书页 / 双栏学者典籍 */}
    <path
      d="M4.2 6.4C4.2 5.7 4.8 5.2 5.5 5.4L11.2 7.1V15.4L5.2 13.7C4.6 13.5 4.2 13.0 4.2 12.4V6.4Z"
      fill="url(#floeBrandIce)"
      fillOpacity="0.92"
    />
    <path
      d="M19.8 6.4C19.8 5.7 19.2 5.2 18.5 5.4L12.8 7.1V15.4L18.8 13.7C19.4 13.5 19.8 13.0 19.8 12.4V6.4Z"
      fill="#38BDF8"
      fillOpacity="0.72"
    />
    {/* 底部几何浮冰底座与水波 */}
    <path
      d="M3.2 17.5L7.8 15.6L12 17.2L16.4 15.6L20.8 17.5L17.6 20.6H6.4L3.2 17.5Z"
      fill="url(#floeBrandIce)"
    />
  </svg>
);

export const PaperListLogo = FloeScholarLogo;

export const TopTitleBar: React.FC<TopTitleBarProps> = ({
  openTabs,
  activePaperId,
  onSelectTab,
  onCloseTab,
  onOpenCommandPalette,
  onGoLibrary,
}) => {
  const isNative = isMacNativeShell();

  return (
    <LiquidSurface
      as="div"
      docked
      material="clear"
      look={{ saturation: 1.35 }}
      className="titlebar"
      style={{ borderRadius: 0 }}
      onMouseDown={(e) => {
        const target = e.target as HTMLElement;
        if (target.closest('.titlebar-no-drag')) return;
        nativeStartWindowDrag();
      }}
    >
      {isNative && <div className="traffic-spacer" />}

      <button
        type="button"
        className="brand-btn titlebar-no-drag"
        onClick={onGoLibrary}
        title="返回论文库"
      >
        <FloeScholarLogo size={18} />
        <span>FloeScholar</span>
      </button>

      {openTabs.length > 0 && (
        <div className="open-tabs-strip titlebar-no-drag">
          {openTabs.map((p) => {
            const active = p.id === activePaperId;
            return (
              <div
                key={p.id}
                role="button"
                tabIndex={0}
                className={`doc-tab-pill ${active ? 'active' : ''}`}
                onClick={() => onSelectTab(p.id)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') onSelectTab(p.id);
                }}
                title={p.title}
              >
                <span>{p.title}</span>
                <X
                  size={12}
                  style={{ flexShrink: 0, opacity: 0.65 }}
                  onClick={(e) => {
                    e.stopPropagation();
                    onCloseTab(p.id);
                  }}
                />
              </div>
            );
          })}
        </div>
      )}

      <button
        type="button"
        className="global-cmd-btn titlebar-no-drag"
        onClick={onOpenCommandPalette}
      >
        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
          <Search size={13} />
          <span>搜索论文、文件夹或功能，点击问 AI...</span>
        </span>
        <kbd
          style={{
            fontSize: 11,
            opacity: 0.75,
            fontFamily: 'SF Mono, Menlo, monospace',
          }}
        >
          ⌘K
        </kbd>
      </button>

      <div className="titlebar-no-drag" style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
        {activePaperId && (
          <button
            type="button"
            className="tb-btn"
            onClick={() => nativeOpenNewWindow(activePaperId)}
            title="在独立新窗口中打开当前论文对比阅读"
          >
            <ExternalLink size={14} />
          </button>
        )}
      </div>
    </LiquidSurface>
  );
};
