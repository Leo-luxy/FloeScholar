import React, { useCallback, useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import {
  ChevronDown,
  ChevronRight,
  EyeOff,
  Merge,
  Pencil,
  RotateCcw,
  Sparkles,
} from 'lucide-react';
import type { ContentBlock, HighlightItem, PageTone, Paper, SentenceUnit } from '../../types';
import { api } from '../../api/client';
import {
  extractRefinedSelection,
  findIntersectingSentenceIds,
  selectEnglishWordAtPoint,
} from '../../utils/wordSelection';

interface ReflowBilingualCanvasProps {
  paper: Paper;
  blocks: ContentBlock[];
  highlights: HighlightItem[];
  transScale: number;
  pageTone: PageTone;
  editMode: boolean;
  hoveredSid: string | null;
  enableDynamicHighlight: boolean;
  jumpTarget: { page: number; blockId?: string; nonce: number } | null;
  onHoverSid: (sid: string | null, leavingId?: string) => void;
  onProgressChange: (pageNum: number, pct: number) => void;
  onOpenImage: (url: string, caption?: string) => void;
  onRefreshPaper: () => Promise<void>;
  onSummaryGenerated: (summary: { sentences: string[]; model?: string }) => void;
  onClickHighlight?: (hl: HighlightItem, anchorX: number, anchorY: number) => void;
  onTextSelected: (info: {
    text: string;
    pageNum: number;
    rects: [];
    blockId: string;
    sentenceId: string;
    anchorX: number;
    anchorY: number;
    isWordOrPhrase: boolean;
  }) => void;
}

export const ReflowBilingualCanvas: React.FC<ReflowBilingualCanvasProps> = ({
  paper,
  blocks,
  highlights,
  transScale,
  pageTone,
  editMode,
  hoveredSid,
  enableDynamicHighlight,
  jumpTarget,
  onHoverSid,
  onProgressChange,
  onOpenImage,
  onRefreshPaper,
  onSummaryGenerated,
  onClickHighlight,
  onTextSelected,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const downPosRef = useRef<{ x: number; y: number } | null>(null);
  const [summaryCollapsed, setSummaryCollapsed] = useState(false);
  const [generatingSummary, setGeneratingSummary] = useState(false);
  const [editingBlockId, setEditingBlockId] = useState<string | null>(null);
  const [editEn, setEditEn] = useState('');
  const [editZh, setEditZh] = useState('');
  const [editType, setEditType] = useState<string>('paragraph');
  const [pulseBlockId, setPulseBlockId] = useState<string | null>(null);

  useEffect(() => {
    if (!jumpTarget || !containerRef.current) return;
    const el = jumpTarget.blockId
      ? containerRef.current.querySelector(`[data-block-id="${jumpTarget.blockId}"]`)
      : containerRef.current.querySelector(`[data-page-num="${jumpTarget.page}"]`);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      if (jumpTarget.blockId) {
        setPulseBlockId(jumpTarget.blockId);
        const t = window.setTimeout(() => setPulseBlockId(null), 2600);
        return () => window.clearTimeout(t);
      }
    }
  }, [jumpTarget]);

  const reportScrollProgress = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const maxScroll = Math.max(0, el.scrollHeight - el.clientHeight);
    let pct = 10;
    if (maxScroll <= 24 || el.scrollTop >= maxScroll - 36) {
      pct = 100;
    } else {
      pct = Math.max(1, Math.min(99, Math.round((el.scrollTop / maxScroll) * 100)));
    }
    const approxPage = Math.max(1, Math.min(paper.page_count || 1, Math.ceil((pct / 100) * (paper.page_count || 1))));
    onProgressChange(approxPage, pct);
  }, [onProgressChange, paper.page_count]);

  useEffect(() => {
    const timer = window.setTimeout(reportScrollProgress, 1800);
    return () => window.clearTimeout(timer);
  }, [paper.id, reportScrollProgress]);

  const toneClass =
    pageTone === 'white' ? 'page-tone-white' : pageTone === 'warm' ? 'page-tone-warm' : 'page-tone-dark';

  const visibleBlocks = blocks.filter((b) => !b.is_hidden);
  const hiddenCount = blocks.length - visibleBlocks.length;
  const hlBySid: Record<string, string> = {};
  const hlItemBySid: Record<string, HighlightItem> = {};
  for (const h of highlights) {
    if (!h.sentence_id) continue;
    for (const sid of h.sentence_id.split(',').map((s) => s.trim()).filter(Boolean)) {
      hlBySid[sid] = h.color;
      hlItemBySid[sid] = h;
    }
  }

  const handleGenerateSummary = async () => {
    setGeneratingSummary(true);
    try {
      const res = await api.generateSummary(paper.id);
      onSummaryGenerated(res.summary);
      setSummaryCollapsed(false);
    } catch (e) {
      alert(`生成摘要失败：${e instanceof Error ? e.message : '未知错误'}`);
    } finally {
      setGeneratingSummary(false);
    }
  };

  const renderDualSentences = (blk: ContentBlock, isZh: boolean) => {
    if (blk.sentences.length === 0) {
      return isZh ? blk.text_zh || '—' : blk.text_en;
    }
    return blk.sentences.map((s: SentenceUnit) => {
      const isHovered = enableDynamicHighlight && hoveredSid === s.id;
      const hlColor = hlBySid[s.id];
      const hlObj = hlItemBySid[s.id];
      const text = isZh ? s.text_zh || '' : s.text_en;
      if (!text && isZh) return null;
      return (
        <span
          key={`${s.id}_${isZh ? 'zh' : 'en'}`}
          data-sent-id={s.id}
          className={`sync-sent ${isHovered ? 'hovered' : ''} ${hlColor ? `hl-${hlColor}` : ''}`}
          onClick={(e) => {
            if (hlObj && onClickHighlight && window.getSelection()?.isCollapsed) {
              e.stopPropagation();
              onClickHighlight(hlObj, e.clientX, e.clientY);
            }
          }}
          onMouseEnter={() => {
            if (enableDynamicHighlight) onHoverSid(s.id);
          }}
          onMouseLeave={() => {
            if (enableDynamicHighlight) onHoverSid(null, s.id);
          }}
        >
          {text}{' '}
        </span>
      );
    });
  };

  return (
    <div
      ref={containerRef}
      onScroll={reportScrollProgress}
      style={{
        flex: 1,
        overflowY: 'auto',
        background: 'var(--bg-reader-stage)',
        padding: '18px 20px 56px',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
      }}
    >
      <div
        className={toneClass}
        style={{
          width: '100%',
          maxWidth: 820,
          borderRadius: 6,
          border: '1px solid',
          padding: '22px 34px 44px',
          boxShadow: 'var(--shadow-paper)',
        }}
      >
        {/* 顶部「✦ AI · 论文摘要」三句话卡片 */}
        <div
          style={{
            borderRadius: 9,
            border: '1px solid rgba(45, 212, 191, 0.25)',
            background: pageTone === 'dark' ? 'rgba(22, 32, 36, 0.65)' : 'rgba(240, 253, 250, 0.85)',
            padding: '11px 14px',
            marginBottom: 20,
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <button
              type="button"
              onClick={() => setSummaryCollapsed((v) => !v)}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 6,
                background: 'transparent',
                border: 'none',
                color: 'var(--accent-teal)',
                fontWeight: 600,
                fontSize: 12.5,
                cursor: 'pointer',
                padding: 0,
              }}
            >
              {summaryCollapsed ? <ChevronRight size={14} /> : <ChevronDown size={14} />}
              <Sparkles size={13} />
              <span>AI · 论文摘要</span>
            </button>

            <button
              type="button"
              disabled={generatingSummary}
              onClick={() => void handleGenerateSummary()}
              style={{
                background: 'transparent',
                border: 'none',
                color: '#3b82f6',
                fontSize: 12,
                cursor: 'pointer',
              }}
            >
              {generatingSummary ? '生成中...' : paper.summary ? '重新生成' : '生成三句话摘要'}
            </button>
          </div>

          {!summaryCollapsed && (
            <div style={{ marginTop: 8, fontSize: 13, lineHeight: 1.54 }}>
              {paper.summary && paper.summary.sentences?.length > 0 ? (
                paper.summary.sentences.map((s, idx) => (
                  <p key={idx} style={{ margin: '4px 0' }}>
                    {s}
                  </p>
                ))
              ) : (
                <div style={{ opacity: 0.65, fontSize: 12.5 }}>
                  点击右上角「生成三句话摘要」，10 秒掌握核心贡献、方法机制与代价边界。
                </div>
              )}
            </div>
          )}
        </div>

        {/* 轻编辑模式恢复栏 */}
        {editMode && hiddenCount > 0 && (
          <div
            style={{
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              padding: '8px 12px',
              borderRadius: 7,
              background: 'rgba(37, 99, 235, 0.14)',
              marginBottom: 14,
              fontSize: 12,
            }}
          >
            <span>已隐藏 {hiddenCount} 个干扰/误删块</span>
            <button
              type="button"
              onClick={async () => {
                await api.restoreHiddenBlocks(paper.id);
                await onRefreshPaper();
              }}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: 5,
                padding: '3px 9px',
                borderRadius: 5,
                border: 'none',
                background: 'var(--accent-blue)',
                color: '#fff',
                cursor: 'pointer',
              }}
            >
              <RotateCcw size={12} />
              <span>一键恢复全部</span>
            </button>
          </div>
        )}

        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {visibleBlocks.map((blk, idx) => {
            const nextBlk = visibleBlocks[idx + 1];
            const isJump = pulseBlockId === blk.id;
            const isEditingThis = editingBlockId === blk.id;

            return (
              <div
                key={blk.id}
                data-block-id={blk.id}
                data-page-num={blk.page_num}
                className={isJump ? 'jump-pulse' : ''}
                style={{
                  position: 'relative',
                  padding: editMode ? '8px 10px' : 0,
                  borderRadius: 7,
                  border: editMode ? '1px dashed rgba(148,163,184,0.35)' : 'none',
                }}
                onMouseDown={(e) => {
                  downPosRef.current = { x: e.clientX, y: e.clientY };
                }}
                onMouseUp={(e) => {
                  const down = downPosRef.current;
                  downPosRef.current = null;
                  const isClick = down && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 4;

                  const sel = window.getSelection();
                  if (sel && !sel.isCollapsed && sel.toString().trim().length > 0) {
                    const refined = extractRefinedSelection(sel, e.currentTarget, blk.page_num);
                    if (refined) {
                      const sentenceId = findIntersectingSentenceIds(refined.range, e.currentTarget, blk, refined.text);
                      onTextSelected({
                        text: refined.text,
                        pageNum: blk.page_num,
                        rects: [],
                        blockId: blk.id,
                        sentenceId,
                        anchorX: refined.anchorX,
                        anchorY: refined.anchorY,
                        isWordOrPhrase: refined.isWordOrPhrase,
                      });
                      return;
                    }
                  }

                  if (isClick) {
                    const picked = selectEnglishWordAtPoint(e.clientX, e.clientY, e.currentTarget, blk.page_num);
                    if (picked) {
                      const selNow = window.getSelection();
                      const sid =
                        selNow && selNow.rangeCount > 0
                          ? findIntersectingSentenceIds(selNow.getRangeAt(0), e.currentTarget, blk, picked.text)
                          : '';
                      onTextSelected({
                        text: picked.text,
                        pageNum: blk.page_num,
                        rects: [],
                        blockId: blk.id,
                        sentenceId: sid,
                        anchorX: picked.anchorX,
                        anchorY: picked.anchorY,
                        isWordOrPhrase: true,
                      });
                    }
                  }
                }}
              >
                {editMode && (
                  <div style={{ display: 'flex', gap: 6, justifyContent: 'flex-end', marginBottom: 6 }}>
                    <button
                      type="button"
                      style={editBtnStyle}
                      onClick={() => {
                        setEditingBlockId(blk.id);
                        setEditEn(blk.text_en);
                        setEditZh(blk.text_zh);
                        setEditType(blk.block_type);
                      }}
                    >
                      <Pencil size={11} />
                      <span>编辑</span>
                    </button>
                    {nextBlk && nextBlk.block_type === 'paragraph' && blk.block_type === 'paragraph' && (
                      <button
                        type="button"
                        style={editBtnStyle}
                        onClick={async () => {
                          await api.mergeBlocks(paper.id, blk.id, nextBlk.id);
                          await onRefreshPaper();
                        }}
                      >
                        <Merge size={11} />
                        <span>合并下一段</span>
                      </button>
                    )}
                    <button
                      type="button"
                      style={{ ...editBtnStyle, color: '#f87171' }}
                      onClick={async () => {
                        await api.editBlock(paper.id, blk.id, { is_hidden: true });
                        await onRefreshPaper();
                      }}
                    >
                      <EyeOff size={11} />
                      <span>删去干扰块</span>
                    </button>
                  </div>
                )}

                {isEditingThis ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                    <select
                      value={editType}
                      onChange={(e) => setEditType(e.target.value)}
                      style={{ width: 140, padding: '4px 8px', borderRadius: 5 }}
                    >
                      <option value="paragraph">正文段落</option>
                      <option value="heading">章节标题</option>
                      <option value="caption">图表说明</option>
                      <option value="reference">参考文献</option>
                    </select>
                    <textarea
                      value={editEn}
                      onChange={(e) => setEditEn(e.target.value)}
                      rows={3}
                      style={{ width: '100%', padding: 8, borderRadius: 6 }}
                    />
                    <textarea
                      value={editZh}
                      onChange={(e) => setEditZh(e.target.value)}
                      rows={3}
                      placeholder="中文译文..."
                      style={{ width: '100%', padding: 8, borderRadius: 6 }}
                    />
                    <div style={{ display: 'flex', gap: 8, justifyContent: 'flex-end' }}>
                      <button type="button" onClick={() => setEditingBlockId(null)} style={editBtnStyle}>
                        取消
                      </button>
                      <button
                        type="button"
                        onClick={async () => {
                          await api.editBlock(paper.id, blk.id, {
                            text_en: editEn,
                            text_zh: editZh,
                            block_type: editType,
                          });
                          setEditingBlockId(null);
                          await onRefreshPaper();
                        }}
                        style={{ ...editBtnStyle, background: 'var(--accent-blue)', color: '#fff' }}
                      >
                        保存修改
                      </button>
                    </div>
                  </div>
                ) : blk.block_type === 'figure' ? (
                  <div style={{ textAlign: 'center', margin: '8px 0' }}>
                    {blk.image_url && (
                      <img
                        src={blk.image_url}
                        alt="论文插图"
                        onClick={() => onOpenImage(blk.image_url)}
                        style={{
                          maxWidth: '100%',
                          maxHeight: 420,
                          borderRadius: 6,
                          cursor: 'zoom-in',
                          background: '#fff',
                          border: '1px solid rgba(128,128,128,0.2)',
                        }}
                      />
                    )}
                  </div>
                ) : blk.block_type === 'table' && blk.table_json ? (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                    <table className="academic-table">
                      <thead>
                        <tr>
                          {(blk.table_json.rows_zh?.[0] || blk.table_json.rows_en[0] || []).map((c, ci) => (
                            <th key={ci}>{c}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {(blk.table_json.rows_zh?.slice(1) || blk.table_json.rows_en.slice(1)).map((row, ri) => (
                          <tr key={ri}>
                            {row.map((c, ci) => (
                              <td key={ci}>{c}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : blk.block_type === 'equation' ? (
                  <div style={{ textAlign: 'center', padding: '6px 0' }}>
                    {blk.image_url ? (
                      <img
                        src={blk.image_url}
                        alt={blk.text_en}
                        onClick={() => onOpenImage(blk.image_url, blk.text_en)}
                        style={{ maxWidth: '90%', maxHeight: 110, cursor: 'zoom-in', background: '#fff', borderRadius: 4 }}
                      />
                    ) : (
                      <ReactMarkdown remarkPlugins={[remarkMath]} rehypePlugins={[rehypeKatex]}>
                        {`$$${blk.latex_or_html || blk.text_en}$$`}
                      </ReactMarkdown>
                    )}
                  </div>
                ) : blk.block_type === 'heading' ? (
                  <div style={{ marginTop: 10 }}>
                    <h2 style={{ margin: 0, fontSize: `${16.5 * transScale}px`, fontWeight: 700, lineHeight: 1.32 }}>
                      {blk.text_zh || blk.text_en}
                    </h2>
                    {blk.text_zh && blk.text_zh !== blk.text_en && (
                      <div style={{ fontSize: 12.5, opacity: 0.58, marginTop: 2 }}>{blk.text_en}</div>
                    )}
                  </div>
                ) : blk.block_type === 'reference' ? (
                  <div style={{ fontSize: 12, opacity: 0.68, lineHeight: 1.4 }}>{blk.text_en}</div>
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                    <div
                      style={{
                        fontSize: `${13.2 * transScale}px`,
                        lineHeight: 1.5,
                        opacity: 0.72,
                      }}
                    >
                      {renderDualSentences(blk, false)}
                    </div>
                    {(blk.text_zh || blk.sentences.some((s) => s.text_zh)) && (
                      <div
                        style={{
                          fontSize: `${13.8 * transScale}px`,
                          lineHeight: 1.52,
                          fontWeight: 450,
                        }}
                      >
                        {renderDualSentences(blk, true)}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
};

const editBtnStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
  padding: '3px 8px',
  borderRadius: 5,
  border: '1px solid rgba(148,163,184,0.35)',
  background: 'rgba(128,128,128,0.12)',
  fontSize: 11.5,
  cursor: 'pointer',
};
