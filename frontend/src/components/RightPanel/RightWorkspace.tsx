import React from 'react';
import { X } from 'lucide-react';
import type { AiContextItem, HighlightItem, PersonaConfig } from '../../types';
import { LiquidSurface } from '../Common/LiquidSurface';
import { ChatPanel } from './ChatPanel';
import { NotesPanel } from './NotesPanel';

interface RightWorkspaceProps {
  width?: number;
  paperId: string;
  activeTab: 'chat' | 'notes';
  personas: PersonaConfig[];
  availableModelOptions: Array<{ providerId: string; providerName: string; model: string }>;
  defaultQaModel: string;
  highlights: HighlightItem[];
  contextItems: AiContextItem[];
  autoAskNonce: number;
  notesRefreshNonce?: number;
  onChangeTab: (tab: 'chat' | 'notes') => void;
  onClose: () => void;
  onRemoveContextItem: (id: string) => void;
  onClearContextItems: () => void;
  onJumpCitation: (page: number, blockId?: string) => void;
  onDeleteHighlight: (hlId: string) => Promise<void>;
  onOpenImage?: (url: string, caption?: string) => void;
  onNoteUpdated?: () => void;
}

export const RightWorkspace: React.FC<RightWorkspaceProps> = ({
  width = 365,
  paperId,
  activeTab,
  personas,
  availableModelOptions,
  defaultQaModel,
  highlights,
  contextItems,
  autoAskNonce,
  notesRefreshNonce = 0,
  onChangeTab,
  onClose,
  onRemoveContextItem,
  onClearContextItems,
  onJumpCitation,
  onDeleteHighlight,
  onOpenImage,
  onNoteUpdated,
}) => {
  return (
    <LiquidSurface
      as="aside"
      docked
      material="clear"
      look={{ saturation: 1.25 }}
      className="glass-sidebar"
      style={{
        width,
        flexShrink: 0,
        display: 'flex',
        flexDirection: 'column',
        overflow: 'hidden',
      }}
    >
      {/* 顶部 对话 / 笔记 切换条 */}
      <div
        style={{
          height: 38,
          padding: '0 10px',
          borderBottom: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 16, height: '100%' }}>
          <button
            type="button"
            onClick={() => onChangeTab('chat')}
            style={{
              height: '100%',
              background: 'transparent',
              border: 'none',
              borderBottom: activeTab === 'chat' ? '2px solid var(--accent-blue)' : '2px solid transparent',
              color: activeTab === 'chat' ? 'var(--text-primary)' : 'var(--text-muted)',
              fontSize: 13,
              fontWeight: activeTab === 'chat' ? 600 : 400,
              cursor: 'pointer',
              padding: '0 2px',
            }}
          >
            对话
          </button>
          <button
            type="button"
            onClick={() => onChangeTab('notes')}
            style={{
              height: '100%',
              background: 'transparent',
              border: 'none',
              borderBottom: activeTab === 'notes' ? '2px solid var(--accent-blue)' : '2px solid transparent',
              color: activeTab === 'notes' ? 'var(--text-primary)' : 'var(--text-muted)',
              fontSize: 13,
              fontWeight: activeTab === 'notes' ? 600 : 400,
              cursor: 'pointer',
              padding: '0 2px',
            }}
          >
            笔记
          </button>
        </div>

        <button type="button" className="tb-btn" onClick={onClose} title="收起右侧栏">
          <X size={14} />
        </button>
      </div>

      {activeTab === 'chat' ? (
        <ChatPanel
          paperId={paperId}
          personas={personas}
          availableModelOptions={availableModelOptions}
          defaultQaModel={defaultQaModel}
          contextItems={contextItems}
          autoAskNonce={autoAskNonce}
          onRemoveContextItem={onRemoveContextItem}
          onClearContextItems={onClearContextItems}
          onJumpCitation={(page, blockId) => onJumpCitation(page, blockId)}
          onOpenImage={onOpenImage}
          onNoteUpdated={onNoteUpdated}
          onSwitchToNotes={() => onChangeTab('notes')}
        />
      ) : (
        <NotesPanel
          paperId={paperId}
          highlights={highlights}
          notesRefreshNonce={notesRefreshNonce}
          onJumpPage={onJumpCitation}
          onDeleteHighlight={onDeleteHighlight}
          onOpenImage={onOpenImage}
        />
      )}
    </LiquidSurface>
  );
};
