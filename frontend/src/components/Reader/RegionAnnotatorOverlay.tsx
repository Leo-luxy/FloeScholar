import React, { useEffect, useRef, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import { CornerDownLeft, Crop, Plus, Sparkles, X } from 'lucide-react';
import type { SentenceUnit } from '../../types';
import { normalizeAcademicText } from '../../utils/wordSelection';
import { LiquidSurface } from '../Common/LiquidSurface';

interface RegionAnnotatorOverlayProps {
  active: boolean;
  hostRef: React.RefObject<HTMLDivElement | null>;
  sentences: SentenceUnit[];
  currentPage: number;
  onAddContext: (item: {
    pageNum: number;
    blockId: string;
    text: string;
    comment: string;
    imageDataUrl: string;
  }) => void;
  onAskNow: (item: {
    pageNum: number;
    blockId: string;
    text: string;
    comment: string;
    imageDataUrl: string;
  }) => void;
  onExit: () => void;
}

interface PendingDraft {
  box: { left: number; top: number; width: number; height: number };
  pageNum: number;
  blockId: string;
  text: string;
  imageDataUrl: string;
}

/**
 * Antigravity 风格全局区域框选批注层：
 * 支持全部 4 种阅读视图下直接拖拽框选图表、公式或段落，自动截取视觉图 + 覆盖文本，
 * 原位弹出液态玻璃批注卡，支持一键「+ 加入 AI 上下文」或「立即问 AI」。
 */
export const RegionAnnotatorOverlay: React.FC<RegionAnnotatorOverlayProps> = ({
  active,
  hostRef,
  sentences,
  currentPage,
  onAddContext,
  onAskNow,
  onExit,
}) => {
  const overlayRef = useRef<HTMLDivElement | null>(null);
  const startPtRef = useRef<{ x: number; y: number } | null>(null);
  const [dragBox, setDragBox] = useState<{ left: number; top: number; width: number; height: number } | null>(null);
  const [draft, setDraft] = useState<PendingDraft | null>(null);
  const [comment, setComment] = useState('');

  useEffect(() => {
    if (!active) {
      startPtRef.current = null;
      setDragBox(null);
      setDraft(null);
      setComment('');
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        if (draft) {
          setDraft(null);
          setDragBox(null);
        } else {
          onExit();
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [active, draft, onExit]);

  const extractRegionPayload = (boxViewport: { left: number; top: number; right: number; bottom: number }) => {
    const hostEl = hostRef.current;
    let detectedPage = currentPage;
    let detectedBlockId = '';
    let capturedImage = '';
    const collectedTexts: string[] = [];

    if (!hostEl) {
      return { pageNum: detectedPage, blockId: '', text: '', imageDataUrl: '' };
    }

    // 1. 探测页面容器并尝试裁剪命中 canvas（PDF 页）或 img（插图）
    const canvases = Array.from(hostEl.querySelectorAll('canvas'));
    for (const canvas of canvases) {
      const cb = canvas.getBoundingClientRect();
      const ix0 = Math.max(cb.left, boxViewport.left);
      const iy0 = Math.max(cb.top, boxViewport.top);
      const ix1 = Math.min(cb.right, boxViewport.right);
      const iy1 = Math.min(cb.bottom, boxViewport.bottom);
      if (ix1 - ix0 > 14 && iy1 - iy0 > 14 && cb.width > 0 && cb.height > 0) {
        const pageWrap = canvas.closest('[data-pdf-page]');
        if (pageWrap) {
          const pn = parseInt(pageWrap.getAttribute('data-pdf-page') || '', 10);
          if (!Number.isNaN(pn)) detectedPage = pn;
        }
        const scaleX = canvas.width / cb.width;
        const scaleY = canvas.height / cb.height;
        const outCanvas = document.createElement('canvas');
        outCanvas.width = Math.max(1, Math.round((ix1 - ix0) * scaleX));
        outCanvas.height = Math.max(1, Math.round((iy1 - iy0) * scaleY));
        const octx = outCanvas.getContext('2d');
        if (octx) {
          octx.drawImage(
            canvas,
            (ix0 - cb.left) * scaleX,
            (iy0 - cb.top) * scaleY,
            (ix1 - ix0) * scaleX,
            (iy1 - iy0) * scaleY,
            0,
            0,
            outCanvas.width,
            outCanvas.height
          );
          capturedImage = outCanvas.toDataURL('image/png');
        }

        // 同步匹配当前 PDF 页内被框选覆盖到的所有英文句子
        const nx0 = (ix0 - cb.left) / cb.width;
        const ny0 = (iy0 - cb.top) / cb.height;
        const nx1 = (ix1 - cb.left) / cb.width;
        const ny1 = (iy1 - cb.top) / cb.height;
        for (const s of sentences) {
          const hit = s.rects.some(
            (r) =>
              r.page === detectedPage &&
              r.x + r.w >= nx0 &&
              r.x <= nx1 &&
              r.y + r.h >= ny0 &&
              r.y <= ny1
          );
          if (hit) {
            if (!detectedBlockId) detectedBlockId = s.block_id;
            const txt = normalizeAcademicText(s.text_en || '');
            if (txt && !collectedTexts.includes(txt)) collectedTexts.push(txt);
          }
        }
        break;
      }
    }

    // 2. 若在右侧译文页或流式双语页框选：扫描命中的 DOM 句子与块元素（同时支持截取内嵌插图）
    if (collectedTexts.length === 0) {
      const sentNodes = Array.from(hostEl.querySelectorAll<HTMLElement>('[data-sent-id]'));
      for (const node of sentNodes) {
        const nb = node.getBoundingClientRect();
        const overlapX = Math.min(nb.right, boxViewport.right) - Math.max(nb.left, boxViewport.left);
        const overlapY = Math.min(nb.bottom, boxViewport.bottom) - Math.max(nb.top, boxViewport.top);
        if (overlapX > 4 && overlapY > 4) {
          const txt = normalizeAcademicText(node.textContent || '');
          if (txt && !collectedTexts.includes(txt)) collectedTexts.push(txt);
          if (!detectedBlockId) {
            const blkEl = node.closest('[data-block-id]');
            if (blkEl) detectedBlockId = blkEl.getAttribute('data-block-id') || '';
          }
          const pageEl = node.closest('[data-page-row], [data-page-num]');
          if (pageEl) {
            const pVal = parseInt(
              pageEl.getAttribute('data-page-row') || pageEl.getAttribute('data-page-num') || '',
              10
            );
            if (!Number.isNaN(pVal)) detectedPage = pVal;
          }
        }
      }
    }

    if (collectedTexts.length === 0) {
      const blkNodes = Array.from(hostEl.querySelectorAll<HTMLElement>('[data-block-id]'));
      for (const blk of blkNodes) {
        const bb = blk.getBoundingClientRect();
        const overlapX = Math.min(bb.right, boxViewport.right) - Math.max(bb.left, boxViewport.left);
        const overlapY = Math.min(bb.bottom, boxViewport.bottom) - Math.max(bb.top, boxViewport.top);
        if (overlapX > 12 && overlapY > 8) {
          if (!detectedBlockId) detectedBlockId = blk.getAttribute('data-block-id') || '';
          const txt = normalizeAcademicText(blk.innerText || '');
          if (txt && !collectedTexts.includes(txt)) collectedTexts.push(txt.slice(0, 500));
        }
      }
    }

    if (!capturedImage) {
      const imgs = Array.from(hostEl.querySelectorAll<HTMLImageElement>('img'));
      for (const img of imgs) {
        const ib = img.getBoundingClientRect();
        const overlapX = Math.min(ib.right, boxViewport.right) - Math.max(ib.left, boxViewport.left);
        const overlapY = Math.min(ib.bottom, boxViewport.bottom) - Math.max(ib.top, boxViewport.top);
        if (overlapX > 16 && overlapY > 16 && img.complete && img.naturalWidth > 0) {
          try {
            const tmp = document.createElement('canvas');
            tmp.width = img.naturalWidth;
            tmp.height = img.naturalHeight;
            const ctx = tmp.getContext('2d');
            if (ctx) {
              ctx.drawImage(img, 0, 0);
              capturedImage = tmp.toDataURL('image/png');
            }
          } catch {
            /* ignore */
          }
          break;
        }
      }
    }

    return {
      pageNum: detectedPage,
      blockId: detectedBlockId,
      text: collectedTexts.join(' ').slice(0, 1200),
      imageDataUrl: capturedImage,
    };
  };

  if (!active) return null;

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (draft) return;
    if (!overlayRef.current) return;
    const rect = overlayRef.current.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;
    startPtRef.current = { x, y };
    setDragBox({ left: x, top: y, width: 0, height: 0 });
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!startPtRef.current || !overlayRef.current) return;
    const rect = overlayRef.current.getBoundingClientRect();
    const curX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
    const curY = Math.max(0, Math.min(rect.height, e.clientY - rect.top));
    const sx = startPtRef.current.x;
    const sy = startPtRef.current.y;
    setDragBox({
      left: Math.min(sx, curX),
      top: Math.min(sy, curY),
      width: Math.abs(curX - sx),
      height: Math.abs(curY - sy),
    });
  };

  const handleMouseUp = () => {
    if (!startPtRef.current || !overlayRef.current) return;
    const rect = overlayRef.current.getBoundingClientRect();
    const box = dragBox;
    startPtRef.current = null;
    if (!box || box.width < 20 || box.height < 20) {
      setDragBox(null);
      return;
    }

    const extracted = extractRegionPayload({
      left: rect.left + box.left,
      top: rect.top + box.top,
      right: rect.left + box.left + box.width,
      bottom: rect.top + box.top + box.height,
    });
    setDraft({
      box,
      pageNum: extracted.pageNum,
      blockId: extracted.blockId,
      text: extracted.text,
      imageDataUrl: extracted.imageDataUrl,
    });
    setComment('');
  };

  const submitAddContext = () => {
    if (!draft) return;
    onAddContext({
      pageNum: draft.pageNum,
      blockId: draft.blockId,
      text: draft.text,
      comment: comment.trim(),
      imageDataUrl: draft.imageDataUrl,
    });
    setDraft(null);
    setDragBox(null);
    setComment('');
  };

  const submitAskNow = () => {
    if (!draft) return;
    onAskNow({
      pageNum: draft.pageNum,
      blockId: draft.blockId,
      text: draft.text,
      comment: comment.trim(),
      imageDataUrl: draft.imageDataUrl,
    });
    setDraft(null);
    setDragBox(null);
    setComment('');
  };

  const overlayW = overlayRef.current?.clientWidth || 800;
  const overlayH = overlayRef.current?.clientHeight || 600;
  const activeBox = draft?.box || dragBox;
  const popLeft = activeBox ? Math.max(14, Math.min(overlayW - 364, activeBox.left)) : 14;
  const preferAbove = activeBox && activeBox.top + activeBox.height + 225 > overlayH;
  const popTop = activeBox
    ? preferAbove
      ? Math.max(48, activeBox.top - 210)
      : Math.min(overlayH - 220, activeBox.top + activeBox.height + 10)
    : 56;

  return (
    <div
      ref={overlayRef}
      onMouseDown={handleMouseDown}
      onMouseMove={handleMouseMove}
      onMouseUp={handleMouseUp}
      style={{
        position: 'absolute',
        inset: 0,
        zIndex: 65,
        cursor: draft ? 'default' : 'crosshair',
        background: 'transparent',
        userSelect: 'none',
      }}
    >
      {/* 顶部液态玻璃提示胶囊 */}
      <motion.div
        initial={{ opacity: 0, y: -8 }}
        animate={{ opacity: 1, y: 0 }}
        onMouseDown={(e) => e.stopPropagation()}
        className="liquid-glass-heavy"
        style={{
          position: 'absolute',
          top: 12,
          left: '50%',
          transform: 'translateX(-50%)',
          padding: '6px 14px',
          borderRadius: 999,
          display: 'inline-flex',
          alignItems: 'center',
          gap: 10,
          fontSize: 12,
          color: 'var(--text-primary)',
          zIndex: 68,
          whiteSpace: 'nowrap',
        }}
      >
        <Crop size={13} color="var(--accent-teal)" />
        <span>连续框选模式：直接圈选公式、图表或段落添加批注（按 Esc 或再点右上角图标退出）</span>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            onExit();
          }}
          style={{
            border: 'none',
            background: 'var(--bg-input)',
            color: 'var(--text-secondary)',
            borderRadius: 999,
            padding: '2px 9px',
            fontSize: 11,
            cursor: 'pointer',
          }}
        >
          退出 (Esc)
        </button>
      </motion.div>

      {/* 框选区域高光框 */}
      {activeBox && activeBox.width > 4 && activeBox.height > 4 && (
        <div
          style={{
            position: 'absolute',
            left: activeBox.left,
            top: activeBox.top,
            width: activeBox.width,
            height: activeBox.height,
            border: '2px solid #2dd4bf',
            background: 'rgba(45, 212, 191, 0.13)',
            boxShadow: '0 0 0 1px rgba(255,255,255,0.28), 0 8px 24px rgba(45, 212, 191, 0.25)',
            borderRadius: 6,
            pointerEvents: 'none',
          }}
        />
      )}

      {/* 原位 Antigravity 风格液态玻璃批注浮层 */}
      <AnimatePresence>
        {draft && (
          <motion.div
            initial={{ opacity: 0, scale: 0.96, y: 6 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.96, y: 4 }}
            transition={{ type: 'spring', stiffness: 460, damping: 32 }}
            onMouseDown={(e) => e.stopPropagation()}
            onMouseUp={(e) => e.stopPropagation()}
            style={{
              position: 'absolute',
              left: popLeft,
              top: popTop,
              width: 356,
              maxWidth: '92%',
              zIndex: 70,
            }}
          >
            <LiquidSurface
              material="regular"
              interactive
              look={{ rim: 0.28, lensing: 0.75, highlight: 0.34 }}
              style={{
                borderRadius: 16,
                padding: 12,
                display: 'flex',
                flexDirection: 'column',
                gap: 9,
              }}
            >
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, fontWeight: 600 }}>
                <Sparkles size={13} color="var(--accent-teal)" />
                <span>框选批注 · 第 {draft.pageNum} 页</span>
              </div>
              <button
                type="button"
                className="tb-btn"
                onClick={() => {
                  setDraft(null);
                  setDragBox(null);
                }}
              >
                <X size={13} />
              </button>
            </div>

            {(draft.imageDataUrl || draft.text) && (
              <div
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 9,
                  padding: '6px 8px',
                  borderRadius: 9,
                  background: 'var(--bg-input)',
                  border: '1px solid var(--border-subtle)',
                }}
              >
                {draft.imageDataUrl && (
                  <img
                    src={draft.imageDataUrl}
                    alt="框选区域"
                    style={{
                      width: 60,
                      height: 44,
                      objectFit: 'cover',
                      borderRadius: 6,
                      border: '1px solid var(--border-strong)',
                      background: '#fff',
                      flexShrink: 0,
                    }}
                  />
                )}
                <div
                  style={{
                    flex: 1,
                    fontSize: 11.5,
                    color: 'var(--text-secondary)',
                    lineHeight: 1.4,
                    display: '-webkit-box',
                    WebkitLineClamp: 3,
                    WebkitBoxOrient: 'vertical',
                    overflow: 'hidden',
                  }}
                >
                  {draft.text || '已捕获视觉选区截图，将作为多模态视觉/位置上下文传给 AI。'}
                </div>
              </div>
            )}

            <textarea
              autoFocus
              rows={2}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') {
                  e.stopPropagation();
                  setDraft(null);
                  setDragBox(null);
                } else if (e.key === 'Enter' && e.shiftKey) {
                  e.preventDefault();
                  submitAddContext();
                } else if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  submitAskNow();
                }
              }}
              placeholder="输入针对该区域的批注或提问（Enter 立即问 AI，⇧Enter 加入上下文）..."
              style={{
                width: '100%',
                borderRadius: 9,
                padding: '7px 10px',
                background: 'var(--bg-input)',
                border: '1px solid var(--border-strong)',
                fontSize: 12.5,
                lineHeight: 1.45,
                outline: 'none',
                resize: 'none',
              }}
            />

            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
              <button
                type="button"
                onClick={submitAddContext}
                style={{
                  flex: 1,
                  height: 30,
                  borderRadius: 8,
                  border: '1px solid rgba(45, 212, 191, 0.36)',
                  background: 'var(--accent-teal-bg)',
                  color: 'var(--accent-teal)',
                  fontSize: 12,
                  fontWeight: 500,
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 5,
                  cursor: 'pointer',
                }}
              >
                <Plus size={13} />
                <span>加入 AI 上下文</span>
              </button>

              <button
                type="button"
                onClick={submitAskNow}
                style={{
                  height: 30,
                  padding: '0 13px',
                  borderRadius: 8,
                  border: 'none',
                  background: 'var(--accent-blue)',
                  color: '#fff',
                  fontSize: 12,
                  fontWeight: 500,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  cursor: 'pointer',
                }}
              >
                <span>立即问 AI</span>
                <CornerDownLeft size={12} />
              </button>
            </div>
            </LiquidSurface>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
};
