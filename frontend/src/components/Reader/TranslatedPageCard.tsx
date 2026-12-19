import React, { useLayoutEffect, useMemo, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import { Languages } from 'lucide-react';
import type { ContentBlock, HighlightItem, PageTone, SentenceUnit } from '../../types';
import {
  extractRefinedSelection,
  findIntersectingSentenceIds,
  selectEnglishWordAtPoint,
} from '../../utils/wordSelection';

interface TranslatedPageCardProps {
  pageNum: number;
  blocks: ContentBlock[];
  highlights: HighlightItem[];
  width: number;
  minHeight?: number;
  transScale: number;
  pageTone: PageTone;
  isPaperTranslated?: boolean;
  hoveredSid: string | null;
  enableDynamicHighlight: boolean;
  jumpPulseBlockId: string | null;
  onHoverSid: (sid: string | null, leavingId?: string) => void;
  onOpenImage: (url: string, caption?: string) => void;
  onTranslatePage?: (pageNum: number, blockIds: string[]) => void;
  onClickHighlight?: (hl: HighlightItem, anchorX: number, anchorY: number) => void;
  onTextSelected: (info: {
    text: string;
    pageNum: number;
    blockId: string;
    sentenceId: string;
    anchorX: number;
    anchorY: number;
    isWordOrPhrase: boolean;
  }) => void;
}

export const TranslatedPageCard: React.FC<TranslatedPageCardProps> = ({
  pageNum,
  blocks,
  highlights,
  width,
  minHeight,
  transScale,
  pageTone,
  isPaperTranslated = false,
  hoveredSid,
  enableDynamicHighlight,
  jumpPulseBlockId,
  onHoverSid,
  onOpenImage,
  onTranslatePage,
  onClickHighlight,
  onTextSelected,
}) => {
  const toneClass =
    pageTone === 'white' ? 'page-tone-white' : pageTone === 'warm' ? 'page-tone-warm' : 'page-tone-dark';

  const visibleBlocks = useMemo(() => blocks.filter((b) => !b.is_hidden), [blocks]);
  const basePageHeight = minHeight || Math.round(width * 1.294);
  const blockRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const downPosRef = useRef<{ x: number; y: number } | null>(null);
  const [blockPositions, setBlockPositions] = useState<Record<string, number>>({});
  const [cardHeight, setCardHeight] = useState<number>(basePageHeight);

  // 仅当左/右半页均存在实质分栏块（宽度 >= 0.27）时，才判定为双栏正文页
  const isTwoColPage = useMemo(() => {
    const subst = (b: ContentBlock) => (b.bbox[2] - b.bbox[0]) >= 0.27 && b.bbox[1] > 0.1 && b.bbox[1] < 0.88;
    const lefts = visibleBlocks.filter((b) => subst(b) && b.bbox[2] <= 0.52);
    const rights = visibleBlocks.filter((b) => subst(b) && b.bbox[0] >= 0.48);
    return lefts.length >= 1 && rights.length >= 1;
  }, [visibleBlocks]);

  // 针对双栏页里跨栏合并的段落，优先取其第一句在当前页的实际位置作为起始锚点，防止宽包围盒漂移或遮挡右栏
  const getAnchorRect = (blk: ContentBlock): [number, number, number, number] => {
    const [bx0, by0, bx1, by1] = blk.bbox;
    const firstRect = blk.sentences?.[0]?.rects?.find((r) => r.page === pageNum);
    if (isTwoColPage && bx0 < 0.44 && bx1 > 0.56 && firstRect && firstRect.w < 0.46) {
      return [firstRect.x, firstRect.y, firstRect.x + firstRect.w, Math.max(firstRect.y + firstRect.h, by1)];
    }
    return [bx0, by0, bx1, by1];
  };

  // 按视觉坐标 (y0 降序优先 -> x0 从左到右) 排列后再做 2D 碰撞，避免作者或居中标题因跨栏序错位被推到页底
  const sortedBlocks = useMemo(() => {
    return [...visibleBlocks].sort((a, b) => {
      const ra = getAnchorRect(a);
      const rb = getAnchorRect(b);
      const ya = Math.round(ra[1] * 200);
      const yb = Math.round(rb[1] * 200);
      if (ya !== yb) return ya - yb;
      return ra[0] - rb[0];
    });
  }, [visibleBlocks, isTwoColPage, pageNum]);

  const isAuthorLikeBlock = (blk: ContentBlock, anchor: [number, number, number, number]) => {
    const en = blk.text_en || '';
    const rawW = anchor[2] - anchor[0];
    return /@/.test(en) || (anchor[1] < 0.47 && rawW < 0.3 && !(blk.text_zh || '').trim());
  };

  const getLane = (blk: ContentBlock, anchor: [number, number, number, number]): 'full' | 'left' | 'right' => {
    if (!isTwoColPage) return 'full';
    const [x0, , x1] = anchor;
    if (x0 < 0.44 && x1 > 0.56) return 'full';
    return (x0 + x1) * 0.5 < 0.5 ? 'left' : 'right';
  };

  // 判定单块精确水平位置与宽度（同时服务于渲染与 2D 防重叠计算）
  const computeBoxX = (blk: ContentBlock): { leftPct: number; widthPct: number; centered: boolean } => {
    const anchor = getAnchorRect(blk);
    const [x0, y0, x1] = anchor;
    const rawW = Math.max(0.05, x1 - x0);
    const centerX = (x0 + x1) * 0.5;
    const isAuthor = isAuthorLikeBlock(blk, anchor);
    const isCenteredHeading = blk.block_type === 'heading' && Math.abs(centerX - 0.5) < 0.06;

    if (isAuthor) {
      const leftPct = Math.max(4, x0 * 100 - 0.8);
      const widthPct = Math.min(95 - leftPct, Math.max(12, rawW * 100 + 1.6));
      return { leftPct, widthPct, centered: true };
    }

    const lane = getLane(blk, anchor);
    if (isCenteredHeading && (!isTwoColPage || lane === 'full')) {
      return { leftPct: 14, widthPct: 72, centered: true };
    }

    if (lane === 'left') {
      return { leftPct: 5.5, widthPct: 42.5, centered: false };
    }
    if (lane === 'right') {
      return { leftPct: 52.0, widthPct: 42.5, centered: false };
    }

    let leftPct = Math.max(5, Math.min(82, x0 * 100));
    let widthPct = Math.max(18, rawW * 100);
    // 单栏长正文与窄幅块适度向两侧舒展，避免中文换行过深拉长页高
    if (blk.block_type === 'paragraph' && y0 > 0.14 && y0 < 0.9 && widthPct < 78) {
      leftPct = Math.max(10, leftPct - 4.5);
      widthPct = Math.min(92 - leftPct, widthPct + 9);
    }
    if (leftPct + widthPct > 95) {
      widthPct = 95 - leftPct;
    }
    return { leftPct, widthPct, centered: isCenteredHeading };
  };

  // 二维矩形碰撞锚定算法：同水平线并排作者/子图各自独立排布，同列/跨列块绝不重叠，紧凑对齐原版页面高度
  useLayoutEffect(() => {
    const placed: Array<{ left: number; right: number; top: number; bottom: number }> = [];
    const nextPos: Record<string, number> = {};
    let maxBottom = basePageHeight;

    for (const blk of sortedBlocks) {
      const el = blockRefs.current[blk.id];
      const measuredH = el ? el.offsetHeight : 22;
      const anchor = getAnchorRect(blk);
      const { leftPct, widthPct } = computeBoxX(blk);
      const rightPct = leftPct + widthPct;
      let placedTop = Math.max(8, Math.round((anchor[1] || 0.05) * basePageHeight));

      // 迭代检查所有水平方向有交集的已放置块，确保不发生垂直重叠
      let adjusted = true;
      let guard = 0;
      while (adjusted && guard < 20) {
        adjusted = false;
        guard += 1;
        for (const p of placed) {
          const horizOverlap = !(p.right <= leftPct + 1.0 || rightPct <= p.left + 1.0);
          if (horizOverlap && placedTop < p.bottom + 2 && placedTop + measuredH > p.top) {
            placedTop = p.bottom + 2;
            adjusted = true;
          }
        }
      }

      placed.push({ left: leftPct, right: rightPct, top: placedTop, bottom: placedTop + measuredH });
      nextPos[blk.id] = placedTop;
      if (placedTop + measuredH + 8 > maxBottom) {
        maxBottom = placedTop + measuredH + 8;
      }
    }

    setBlockPositions(nextPos);
    setCardHeight(maxBottom);
  }, [sortedBlocks, basePageHeight, width, transScale, isTwoColPage]);

  const highlightedSentenceIds = new Set<string>();
  const hlColorBySid: Record<string, string> = {};
  const hlItemBySid: Record<string, HighlightItem> = {};
  for (const h of highlights) {
    if (!h.sentence_id) continue;
    for (const sid of h.sentence_id.split(',').map((s) => s.trim()).filter(Boolean)) {
      highlightedSentenceIds.add(sid);
      hlColorBySid[sid] = h.color;
      hlItemBySid[sid] = h;
    }
  }

  // 检查每个应译块是否已「句句完整译完」（避免块首句已译、后半段仍残留英文时不显示「译此页」）
  const isBlockFullyTranslated = (b: ContentBlock): boolean => {
    if (b.block_type === 'table' && b.table_json) {
      return JSON.stringify(b.table_json.rows_zh) !== JSON.stringify(b.table_json.rows_en);
    }
    if (b.sentences && b.sentences.length > 0) {
      if (b.sentences.length === 1 && (b.text_zh || '').trim()) return true;
      return b.sentences.every((s) => (s.text_en || '').trim().length <= 2 || Boolean((s.text_zh || '').trim()));
    }
    return Boolean((b.text_zh || '').trim());
  };

  const untranslatedIds = visibleBlocks
    .filter((b, idx) => {
      if (!['heading', 'paragraph', 'caption', 'table'].includes(b.block_type)) return false;
      if (isBlockFullyTranslated(b)) return false;
      const en = (b.text_en || '').trim();
      if (en.length <= 24 && b.block_type !== 'table') {
        if (!(b.sentences && b.sentences.length > 1)) return false;
      }
      if (idx === 0 && b.block_type === 'heading' && isPaperTranslated) return false;
      if (/^(references|bibliography)$/i.test(en)) return false;
      if (/@/.test(en)) return false;
      if (b.bbox[1] < 0.46 && /\b(university|institute|research|google|lab|ieee|department)\b/i.test(en) && en.length < 140) {
        return false;
      }
      return true;
    })
    .map((b) => b.id);

  // 紧凑字号随页面宽度缩放，让中文译文高度尽量贴合原版英文页面高度
  const bodyFontPx = Math.max(8.8, Math.min(11.2, width * 0.0172)) * transScale;

  const handleBlockMouseUp = (e: React.MouseEvent<HTMLDivElement>, blk: ContentBlock) => {
    const down = downPosRef.current;
    downPosRef.current = null;
    const isClick = down && Math.hypot(e.clientX - down.x, e.clientY - down.y) < 4;

    const sel = window.getSelection();
    if (sel && !sel.isCollapsed && sel.toString().trim().length > 0) {
      const refined = extractRefinedSelection(sel, e.currentTarget, pageNum);
      if (refined) {
        const sentenceId = findIntersectingSentenceIds(refined.range, e.currentTarget, blk, refined.text);
        onTextSelected({
          text: refined.text,
          pageNum,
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
      const picked = selectEnglishWordAtPoint(e.clientX, e.clientY, e.currentTarget, pageNum);
      if (picked) {
        const selNow = window.getSelection();
        const sid =
          selNow && selNow.rangeCount > 0
            ? findIntersectingSentenceIds(selNow.getRangeAt(0), e.currentTarget, blk, picked.text)
            : '';
        onTextSelected({
          text: picked.text,
          pageNum,
          blockId: blk.id,
          sentenceId: sid,
          anchorX: picked.anchorX,
          anchorY: picked.anchorY,
          isWordOrPhrase: true,
        });
      }
    }
  };

  const renderSentenceSpan = (s: SentenceUnit, blockFallbackZh = '') => {
    const isHovered = enableDynamicHighlight && hoveredSid === s.id;
    const hlColor = hlColorBySid[s.id];
    const hlObj = hlItemBySid[s.id];
    const displayText = (s.text_zh || '').trim() || blockFallbackZh || s.text_en;

    return (
      <span
        key={s.id}
        data-trans-sid={s.id}
        data-sent-id={s.id}
        className={`sync-sent ${isHovered ? 'hovered' : ''} ${
          highlightedSentenceIds.has(s.id) ? `hl-${hlColor || 'amber'}` : ''
        }`}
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
        {displayText}{' '}
      </span>
    );
  };

  return (
    <div
      className={toneClass}
      style={{
        width,
        height: cardHeight,
        borderRadius: 4,
        border: '1px solid',
        boxShadow: 'var(--shadow-paper)',
        fontSize: `${bodyFontPx}px`,
        lineHeight: 1.3,
        position: 'relative',
        overflow: 'hidden',
      }}
    >
      {untranslatedIds.length > 0 && onTranslatePage && (
        <button
          type="button"
          onClick={() => onTranslatePage(pageNum, untranslatedIds)}
          title="快速翻译本页剩余段落"
          style={{
            position: 'absolute',
            top: 8,
            right: 10,
            zIndex: 12,
            display: 'inline-flex',
            alignItems: 'center',
            gap: 4,
            padding: '2px 8px',
            borderRadius: 5,
            border: '1px solid rgba(45, 212, 191, 0.35)',
            background: 'rgba(45, 212, 191, 0.14)',
            color: '#0d9488',
            fontSize: 10.5,
            fontWeight: 500,
            cursor: 'pointer',
          }}
        >
          <Languages size={11} />
          <span>译此页</span>
        </button>
      )}

      {sortedBlocks.length === 0 ? (
        <div style={{ opacity: 0.45, textAlign: 'center', marginTop: 80 }}>第 {pageNum} 页暂无可重排译文块</div>
      ) : (
        sortedBlocks.map((blk) => {
          const isJump = jumpPulseBlockId === blk.id;
          const anchor = getAnchorRect(blk);
          const { leftPct, widthPct, centered } = computeBoxX(blk);
          const topPx = blockPositions[blk.id] ?? Math.round((anchor[1] || 0.05) * basePageHeight);
          const txtRaw = (blk.text_zh || blk.text_en || '').trim();
          const isAuthor = isAuthorLikeBlock(blk, anchor);
          const isCompactMeta =
            blk.block_type === 'footnote' ||
            /^[∗†‡§*]/.test(txtRaw) ||
            anchor[1] < 0.14 ||
            anchor[1] > 0.9 ||
            isAuthor;

          return (
            <div
              key={blk.id}
              ref={(el) => {
                blockRefs.current[blk.id] = el;
              }}
              data-block-id={blk.id}
              className={isJump ? 'jump-pulse' : ''}
              onMouseDown={(e) => {
                downPosRef.current = { x: e.clientX, y: e.clientY };
              }}
              onMouseUp={(e) => handleBlockMouseUp(e, blk)}
              style={{
                position: 'absolute',
                top: topPx,
                left: `${leftPct}%`,
                width: `${widthPct}%`,
                overflowWrap: 'anywhere',
                transition: 'top 0.12s ease',
              }}
            >
              {blk.block_type === 'figure' ? (
                <div style={{ textAlign: 'center' }}>
                  {blk.image_url && (
                    <img
                      src={blk.image_url}
                      alt="论文插图"
                      onClick={() => onOpenImage(blk.image_url)}
                      style={{
                        maxWidth: '100%',
                        maxHeight: Math.round(basePageHeight * 0.42),
                        borderRadius: 5,
                        cursor: 'zoom-in',
                        background: '#fff',
                        border: '1px solid rgba(128,128,128,0.16)',
                      }}
                    />
                  )}
                </div>
              ) : blk.block_type === 'table' && blk.table_json ? (
                <div style={{ overflowX: 'auto' }}>
                  <table className="academic-table" style={{ fontSize: `${Math.max(9.5, bodyFontPx * 0.86)}px`, margin: 0 }}>
                    {(blk.table_json.rows_zh?.length ? blk.table_json.rows_zh : blk.table_json.rows_en).length > 0 && (
                      <thead>
                        <tr>
                          {(blk.table_json.rows_zh?.[0] || blk.table_json.rows_en[0]).map((cell, cIdx) => (
                            <th key={cIdx}>{cell}</th>
                          ))}
                        </tr>
                      </thead>
                    )}
                    <tbody>
                      {(blk.table_json.rows_zh?.slice(1) || blk.table_json.rows_en.slice(1)).map((row, rIdx) => (
                        <tr key={rIdx}>
                          {row.map((cell, cIdx) => (
                            <td key={cIdx}>{cell}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : blk.block_type === 'equation' ? (
                <div style={{ textAlign: 'center', overflowX: 'auto' }}>
                  {blk.image_url ? (
                    <img
                      src={blk.image_url}
                      alt={blk.text_en}
                      onClick={() => onOpenImage(blk.image_url, blk.text_en)}
                      style={{ maxWidth: '94%', maxHeight: 72, borderRadius: 4, cursor: 'zoom-in', background: '#fff' }}
                    />
                  ) : (
                    <ReactMarkdown remarkPlugins={[remarkMath]} rehypePlugins={[rehypeKatex]}>
                      {`$$${blk.latex_or_html || blk.text_en}$$`}
                    </ReactMarkdown>
                  )}
                </div>
              ) : blk.block_type === 'heading' ? (
                <h3
                  style={{
                    margin: 0,
                    fontSize: `${bodyFontPx * 1.12}px`,
                    fontWeight: 700,
                    lineHeight: 1.24,
                    textAlign: centered ? 'center' : 'left',
                  }}
                >
                  {blk.sentences.length > 0
                    ? blk.sentences.map((s) =>
                        renderSentenceSpan(s, blk.sentences.length === 1 ? blk.text_zh : '')
                      )
                    : blk.text_zh || blk.text_en}
                </h3>
              ) : blk.block_type === 'reference' ? (
                <div style={{ fontSize: `${bodyFontPx * 0.82}px`, opacity: 0.72, lineHeight: 1.28 }}>{blk.text_en}</div>
              ) : blk.block_type === 'caption' || isCompactMeta ? (
                <div
                  style={{
                    fontSize: `${bodyFontPx * (isCompactMeta ? 0.77 : 0.85)}px`,
                    opacity: isCompactMeta && anchor[1] < 0.14 ? 0.78 : 0.88,
                    lineHeight: 1.22,
                    textAlign: isAuthor || (anchor[1] < 0.14 && centered) ? 'center' : 'left',
                  }}
                >
                  {blk.sentences.length > 0
                    ? blk.sentences.map((s) => renderSentenceSpan(s))
                    : blk.text_zh || blk.text_en}
                </div>
              ) : (
                <p style={{ margin: 0, textAlign: 'justify' }}>
                  {blk.sentences.length > 0
                    ? blk.sentences.map((s) => renderSentenceSpan(s))
                    : blk.text_zh || blk.text_en}
                </p>
              )}
            </div>
          );
        })
      )}

      <div style={{ position: 'absolute', bottom: 7, right: 12, fontSize: 10, opacity: 0.45 }}>{pageNum}</div>
    </div>
  );
};
