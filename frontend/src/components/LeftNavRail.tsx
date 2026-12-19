import React from 'react';
import { motion } from 'framer-motion';
import { BarChart3, BookOpen, Library, PanelLeftClose, PanelLeftOpen, Search, Settings } from 'lucide-react';
import type { MainTab } from '../types';
import { LiquidSurface } from './Common/LiquidSurface';

interface LeftNavRailProps {
  activeTab: MainTab;
  hasActivePaper: boolean;
  sidebarCollapsed: boolean;
  onSelectTab: (tab: MainTab) => void;
  onOpenSettings: () => void;
  onToggleSidebar: () => void;
}

export const LeftNavRail: React.FC<LeftNavRailProps> = ({
  activeTab,
  hasActivePaper,
  sidebarCollapsed,
  onSelectTab,
  onOpenSettings,
  onToggleSidebar,
}) => {
  const navItems: Array<{ id: MainTab; icon: React.ComponentType<{ size?: number | string }>; title: string }> = [
    { id: 'reader', icon: BookOpen, title: hasActivePaper ? '阅读器' : '阅读器（请先在论文库打开论文）' },
    { id: 'library', icon: Library, title: '论文库' },
    { id: 'discover', icon: Search, title: '找论文（谷歌学术 / 中国知网 / arXiv）' },
    { id: 'career', icon: BarChart3, title: '阅读生涯（时长热力图与词云统计）' },
  ];

  return (
    <LiquidSurface
      as="aside"
      docked
      material="clear"
      look={{ saturation: 1.3 }}
      className="left-rail"
      aria-label="主导航"
    >
      <div className="rail-group">
        {navItems.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              className={`rail-btn ${active ? 'active' : ''}`}
              onClick={() => onSelectTab(item.id)}
              title={item.title}
            >
              {active && (
                <motion.span
                  layoutId="rail-active-pill"
                  className="rail-active-pill"
                  transition={{ type: 'spring', stiffness: 460, damping: 34, mass: 0.72 }}
                />
              )}
              <Icon size={17} />
            </button>
          );
        })}
      </div>

      <div className="rail-group">
        <button type="button" className="rail-btn" onClick={onOpenSettings} title="设置">
          <Settings size={17} />
        </button>

        <button
          type="button"
          className="rail-btn"
          onClick={onToggleSidebar}
          title={sidebarCollapsed ? '展开侧栏' : '收起侧栏'}
        >
          {sidebarCollapsed ? <PanelLeftOpen size={16} /> : <PanelLeftClose size={16} />}
        </button>
      </div>
    </LiquidSurface>
  );
};
