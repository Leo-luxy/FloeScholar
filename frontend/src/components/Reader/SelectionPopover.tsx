import React, { useEffect, useState } from 'react';
import { BookOpen, Check, Copy, Languages, MessageSquarePlus, PlusCircle, StickyNote, Trash2, X } from 'lucide-react';
import type { DictionaryResult, HighlightColor, HighlightItem } from '../../types';

interface SelectionPopoverProps {
  selection: {
    text: string;
    pageNum: number;
    rects: Array<{ page: number; x: number; y: number; w: number; h: number }>;
    blockId: string;
    sentenceId: string;
    anchorX: number;
    anchorY: number;
    isWordOrPhrase?: boolean;
  } | null;
  dictResult: DictionaryResult | null;
  activeHighlight: { hl: HighlightItem; anchorX: number; anchorY: number } | null;
  snippetTranslation: string | null;
  onHighlight: (color: HighlightColor) => void;
  onTranslateSnippet: () => void;
  onAddToContext: () => void;
  onAskAi: () => void;
  onSaveNote: (noteText: string) => Promise<void>;
  onDeleteHighlight: (hlId: string) => void;
  onClose: () => void;
}

const COLORS: Array<{ id: HighlightColor; hex: string; label: string }> = [
  { id: 'amber', hex: '#f59e0b', label: '琥珀' },
  { id: 'teal', hex: '#2dd4bf', label: '青绿' },
  { id: 'blue', hex: '#3b82f6', label: '晴蓝' },
  { id: 'rose', hex: '#f43f5e', label: '绯红' },
];

export const SelectionPopover: React.FC<SelectionPopoverProps> = ({
  selection,
  dictResult,
  activeHighlight,
  snippetTranslation,
  onHighlight,
  onTranslateSnippet,
  onAddToContext,
  onAskAi,
  onSaveNote,
  onDeleteHighlight,
  onClose,
}) => {
  const [noting, setNoting] = useState(false);
  const [noteInput, setNoteInput] = useState('');
  const [copied, setCopied] = useState(false);

  // 每次切换选中的单词或句子时强制重置笔记输入与复制状态，避免残留上次状态
  useEffect(() => {
    setNoting(false);
    setNoteInput('');
    setCopied(false);
  }, [selection?.text, selection?.anchorX, selection?.anchorY]);

  // 阻止 mousedown 与 click 冒泡到 window，避免点击气泡按钮时窗口监听器先把它销毁
  const stopBubble = (e: React.SyntheticEvent) => {
    e.stopPropagation();
  };

  // 1. 点击已有高亮：一键取消浮层
  if (activeHighlight) {
    const left = Math.max(12, Math.min(window.innerWidth - 220, activeHighlight.anchorX - 90));
    const top = Math.max(52, activeHighlight.anchorY - 46);
    return (
      <div
        className="selection-popover-card"
        onMouseDown={stopBubble}
        onClick={stopBubble}
        style={{
          position: 'fixed',
          top,
          left,
          zIndex: 920,
          borderRadius: 10,
          padding: '5px 8px',
          display: 'flex',
          alignItems: 'center',
          gap: 8,
        }}
      >
        <button
          type="button"
          onClick={() => onDeleteHighlight(activeHighlight.hl.id)}
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: 5,
            background: 'transparent',
            border: 'none',
            color: '#f87171',
            fontSize: 12,
            cursor: 'pointer',
          }}
        >
          <Trash2 size={13} />
          <span>取消高亮</span>
        </button>
        <button type="button" className="tb-btn" onClick={onClose}>
          <X size={12} />
        </button>
      </div>
    );
  }

  if (!selection) return null;

  const hasDictCard = Boolean(dictResult);
  const left = Math.max(12, Math.min(window.innerWidth - 452, selection.anchorX - 180));
  const placeAbove = selection.anchorY > 220;
  const posStyle: React.CSSProperties = placeAbove
    ? { bottom: Math.max(12, window.innerHeight - selection.anchorY + 12) }
    : { top: Math.max(52, selection.anchorY + 24) };

  return (
    <div
      data-testid="selection-popover"
      onMouseDown={stopBubble}
      onMouseUp={stopBubble}
      onClick={stopBubble}
      style={{
        position: 'fixed',
        ...posStyle,
        left,
        zIndex: 920,
        display: 'flex',
        flexDirection: 'column',
        gap: 6,
        width: 'max-content',
        minWidth: hasDictCard ? 360 : undefined,
        maxWidth: 440,
      }}
    >
      {/* 离线词典释义气泡（按词性换行，多个意思用分号隔开） */}
      {dictResult && (
        <div
          data-testid="selection-dict-card"
          className="selection-popover-card"
          style={{
            borderRadius: 14,
            padding: '10px 13px',
            maxWidth: 440,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 }}>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 7, flexWrap: 'wrap' }}>
              <span style={{ fontWeight: 700, fontSize: 14 }}>{dictResult.word}</span>
              {dictResult.phonetic && (
                <span style={{ fontSize: 12, color: 'var(--accent-teal)' }}>{dictResult.phonetic}</span>
              )}
              <span style={{ fontSize: 10.5, color: 'var(--text-muted)', display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                <BookOpen size={10} />
                <span>离线词典</span>
              </span>
            </div>
            <button type="button" className="tb-btn" onClick={onClose}>
              <X size={13} />
            </button>
          </div>

          {dictResult.lemma && dictResult.lemma !== dictResult.word.toLowerCase() && (
            <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 3 }}>原形：{dictResult.lemma}</div>
          )}

          {dictResult.parts && dictResult.parts.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, lineHeight: 1.48 }}>
              {dictResult.parts.map((pt, i) => (
                <div key={i}>
                  <strong style={{ color: 'var(--popover-pos-color)' }}>{pt.word}</strong>
                  {pt.phonetic ? <span style={{ color: 'var(--accent-teal)', marginLeft: 4 }}>{pt.phonetic}</span> : null}
                  {pt.entries && pt.entries.length > 0 ? (
                    <div style={{ paddingLeft: 8, marginTop: 1 }}>
                      {pt.entries.map((en, j) => (
                        <div key={j}>
                          <span style={{ color: 'var(--popover-pos-color)', fontWeight: 600, marginRight: 5 }}>{en.pos}</span>
                          <span>{en.meaning}</span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <>
                      {pt.pos ? <span style={{ color: 'var(--text-muted)', marginLeft: 4 }}>{pt.pos}</span> : null}
                      <span style={{ marginLeft: 5 }}>{pt.meaning}</span>
                    </>
                  )}
                </div>
              ))}
            </div>
          ) : dictResult.entries && dictResult.entries.length > 0 ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 3, fontSize: 12.5, lineHeight: 1.5 }}>
              {dictResult.entries.map((en, idx) => (
                <div key={idx} style={{ display: 'flex', alignItems: 'baseline', gap: 6 }}>
                  <span style={{ color: 'var(--popover-pos-color)', fontWeight: 600, minWidth: 26, flexShrink: 0 }}>{en.pos}</span>
                  <span>{en.meaning}</span>
                </div>
              ))}
            </div>
          ) : (
            <div style={{ fontSize: 12.5, lineHeight: 1.5 }}>
              {dictResult.pos && <span style={{ color: 'var(--popover-pos-color)', marginRight: 5, fontWeight: 600 }}>{dictResult.pos}</span>}
              <span>{dictResult.meaning}</span>
            </div>
          )}
        </div>
      )}

      {/* 单行紧凑划词快捷操作条（复制键不再换行） */}
      <div
        data-testid="selection-action-bar"
        className="selection-popover-card"
        style={{
          display: 'inline-flex',
          alignItems: 'center',
          gap: 2,
          borderRadius: 999,
          padding: '4px 9px',
          flexWrap: 'nowrap',
          whiteSpace: 'nowrap',
          width: 'max-content',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 4, paddingRight: 5, marginRight: 2, borderRight: '1px solid var(--border-subtle)', flexShrink: 0 }}>
          {COLORS.map((c) => (
            <button
              key={c.id}
              type="button"
              title={`高亮（${c.label}）`}
              onClick={() => onHighlight(c.id)}
              style={{
                width: 13,
                height: 13,
                borderRadius: '50%',
                border: '1px solid rgba(128,128,128,0.32)',
                background: c.hex,
                cursor: 'pointer',
                padding: 0,
              }}
            />
          ))}
        </div>

        <button type="button" className="tb-btn" style={{ padding: '0 6px', whiteSpace: 'nowrap' }} onClick={onTranslateSnippet} title="AI 语境翻译">
          <Languages size={12} />
          <span>翻译</span>
        </button>

        <button type="button" className="tb-btn" style={{ padding: '0 6px', whiteSpace: 'nowrap' }} onClick={onAddToContext} title="将选中内容加入右侧 AI 上下文">
          <PlusCircle size={12} color="var(--accent-blue-hover)" />
          <span>+上下文</span>
        </button>

        <button type="button" className="tb-btn" style={{ padding: '0 6px', whiteSpace: 'nowrap' }} onClick={onAskAi} title="引用此段并向 AI 提问">
          <MessageSquarePlus size={12} color="var(--accent-teal)" />
          <span>问 AI</span>
        </button>

        <button
          type="button"
          className={`tb-btn ${noting ? 'active' : ''}`}
          style={{ padding: '0 6px', whiteSpace: 'nowrap' }}
          onClick={() => setNoting((v) => !v)}
          title="添加到 Markdown 笔记"
        >
          <StickyNote size={12} />
          <span>笔记</span>
        </button>

        <button
          type="button"
          className="tb-btn"
          style={{ padding: '0 5px', color: 'inherit' }}
          onClick={() => {
            void navigator.clipboard.writeText(selection.text);
            setCopied(true);
            window.setTimeout(() => onClose(), 550);
          }}
          title="复制"
        >
          {copied ? <Check size={12} color="var(--accent-teal)" /> : <Copy size={12} />}
        </button>
      </div>

      {/* 内联批注输入框（替代浏览器原生 prompt，在 macOS WKWebView 内 100% 可用） */}
      {noting && (
        <div
          className="selection-popover-card"
          style={{
            borderRadius: 12,
            padding: 8,
            display: 'flex',
            gap: 6,
          }}
        >
          <input
            autoFocus
            value={noteInput}
            onChange={(e) => setNoteInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                const txt = noteInput;
                setNoting(false);
                setNoteInput('');
                void onSaveNote(txt);
              }
            }}
            placeholder="输入批注（可留空直接摘录）..."
            style={{
              flex: 1,
              height: 28,
              padding: '0 8px',
              borderRadius: 6,
              background: 'var(--bg-input)',
              border: '1px solid var(--border-subtle)',
              fontSize: 12,
              outline: 'none',
            }}
          />
          <button
            type="button"
            onClick={() => {
              const txt = noteInput;
              setNoting(false);
              setNoteInput('');
              void onSaveNote(txt);
            }}
            style={{
              height: 28,
              padding: '0 10px',
              borderRadius: 6,
              border: 'none',
              background: 'var(--accent-blue)',
              color: '#fff',
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            保存
          </button>
        </div>
      )}

      {snippetTranslation && (
        <div
          className="selection-popover-card"
          style={{
            borderRadius: 13,
            padding: '9px 12px',
            fontSize: 12.5,
            lineHeight: 1.55,
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
            <span style={{ fontSize: 11, color: 'var(--accent-teal)', fontWeight: 600 }}>语境译文</span>
            <X size={13} style={{ cursor: 'pointer' }} onClick={onClose} />
          </div>
          {snippetTranslation}
        </div>
      )}
    </div>
  );
};
