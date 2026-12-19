import React, { useEffect, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import pdfWorkerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url';
import type { HighlightItem, SentenceUnit } from '../../types';
import { extractRefinedSelection, selectEnglishWordAtPoint } from '../../utils/wordSelection';

pdfjsLib.GlobalWorkerOptions.workerSrc = pdfWorkerUrl;

interface PdfPageRendererProps {
  pdfDoc: pdfjsLib.PDFDocumentProxy | null;
  pageNum: number;
  width: number;
  priorityRender?: boolean;
  pageSentences: SentenceUnit[];
  pageHighlights: HighlightItem[];
  hoveredSid: string | null;
  enableDynamicHighlight: boolean;
  cropMode: boolean;
  jumpPulseBlockId: string | null;
  onHoverSid: (sid: string | null) => void;
  onTextSelected: (info: {
    text: string;
    pageNum: number;
    rects: Array<{ page: number; x: number; y: number; w: number; h: number }>;
    blockId: string;
    sentenceId: string;
    anchorX: number;
    anchorY: number;
    isWordOrPhrase: boolean;
  }) => void;
  onClickHighlight: (hl: HighlightItem, anchorX: number, anchorY: number) => void;
  onCropCaptured: (dataUrl: string, pageNum: number, coveredText: string) => void;
  onMeasuredHeight?: (pageNum: number, height: number) => void;
}

export const PdfPageRenderer: React.FC<PdfPageRendererProps> = ({
  pdfDoc,
  pageNum,
  width,
  priorityRender = false,
  pageSentences,
  pageHighlights,
  hoveredSid,
  enableDynamicHighlight,
  cropMode,
  jumpPulseBlockId,
  onHoverSid,
  onTextSelected,
  onClickHighlight,
  onCropCaptured,
  onMeasuredHeight,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const textLayerRef = useRef<HTMLDivElement | null>(null);
  const [pageHeight, setPageHeight] = useState(Math.round(width * 1.294));
  const [shouldRender, setShouldRender] = useState(Boolean(priorityRender));
  const [cropRect, setCropRect] = useState<{ x0: number; y0: number; x1: number; y1: number } | null>(null);
  const cropStartRef = useRef<{ x: number; y: number } | null>(null);
  const pointerDownPosRef = useRef<{ x: number; y: number } | null>(null);

  useEffect(() => {
    if (priorityRender) setShouldRender(true);
  }, [priorityRender]);

  useEffect(() => {
    if (shouldRender || !containerRef.current) return;
    const el = containerRef.current;
    const io = new IntersectionObserver(
      (entries) => {
        if (entries.some((e) => e.isIntersecting)) {
          setShouldRender(true);
          io.disconnect();
        }
      },
      { rootMargin: '1200px 0px' }
    );
    io.observe(el);
    return () => io.disconnect();
  }, [shouldRender]);

  useEffect(() => {
    if (!shouldRender) return;
    let cancelled = false;
    let renderTask: pdfjsLib.RenderTask | null = null;

    async function renderPage() {
      if (!pdfDoc || !canvasRef.current) return;
      const page = await pdfDoc.getPage(pageNum);
      if (cancelled) return;

      const baseVp = page.getViewport({ scale: 1 });
      const scale = width / baseVp.width;
      const viewport = page.getViewport({ scale });
      const dpr = window.devicePixelRatio || 2;

      const canvas = canvasRef.current;
      const ctx = canvas.getContext('2d');
      if (!ctx) return;

      canvas.width = Math.floor(viewport.width * dpr);
      canvas.height = Math.floor(viewport.height * dpr);
      canvas.style.width = `${Math.floor(viewport.width)}px`;
      canvas.style.height = `${Math.floor(viewport.height)}px`;

      const h = Math.floor(viewport.height);
      setPageHeight(h);
      onMeasuredHeight?.(pageNum, h);

      renderTask = page.render({
        canvasContext: ctx,
        viewport,
        transform: [dpr, 0, 0, dpr, 0, 0],
      });
      await renderTask.promise.catch(() => {});
      if (cancelled) return;

      if (textLayerRef.current) {
        const tlDiv = textLayerRef.current;
        tlDiv.innerHTML = '';
        tlDiv.style.setProperty('--scale-factor', String(viewport.scale));
        tlDiv.style.width = `${Math.floor(viewport.width)}px`;
        tlDiv.style.height = `${Math.floor(viewport.height)}px`;
        const textContent = await page.getTextContent();
        if (cancelled) return;
        const tl = new pdfjsLib.TextLayer({
          textContentSource: textContent,
          container: tlDiv,
          viewport,
        });
        await tl.render().catch(() => {});
      }
    }

    void renderPage();
    return () => {
      cancelled = true;
      renderTask?.cancel();
    };
  }, [pdfDoc, pageNum, width, shouldRender]);

  const findSentenceAtPoint = (normX: number, normY: number): SentenceUnit | null => {
    for (const s of pageSentences) {
      for (const r of s.rects) {
        if (r.page !== pageNum) continue;
        if (
          normX >= r.x - 0.008 &&
          normX <= r.x + r.w + 0.008 &&
          normY >= r.y - 0.005 &&
          normY <= r.y + r.h + 0.005
        ) {
          return s;
        }
      }
    }
    return null;
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (cropMode) {
      if (cropStartRef.current && containerRef.current) {
        const rect = containerRef.current.getBoundingClientRect();
        const curX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
        const curY = Math.max(0, Math.min(rect.height, e.clientY - rect.top));
        setCropRect({
          x0: Math.min(cropStartRef.current.x, curX),
          y0: Math.min(cropStartRef.current.y, curY),
          x1: Math.max(cropStartRef.current.x, curX),
          y1: Math.max(cropStartRef.current.y, curY),
        });
      }
      return;
    }

    if (!enableDynamicHighlight || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const nx = (e.clientX - rect.left) / rect.width;
    const ny = (e.clientY - rect.top) / rect.height;
    const hit = findSentenceAtPoint(nx, ny);
    const nextSid = hit ? hit.id : null;
    if (nextSid !== hoveredSid) {
      onHoverSid(nextSid);
    }
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    pointerDownPosRef.current = { x: e.clientX, y: e.clientY };
    if (!cropMode || !containerRef.current) return;
    const rect = containerRef.current.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;
    cropStartRef.current = { x: sx, y: sy };
    setCropRect({ x0: sx, y0: sy, x1: sx, y1: sy });
  };

  const handleMouseUp = (e: React.MouseEvent<HTMLDivElement>) => {
    if (cropMode && cropStartRef.current && containerRef.current && canvasRef.current) {
      const box = cropRect;
      cropStartRef.current = null;
      setCropRect(null);
      if (box && box.x1 - box.x0 > 18 && box.y1 - box.y0 > 18) {
        const rect = containerRef.current.getBoundingClientRect();
        const canvas = canvasRef.current;
        const scaleX = canvas.width / rect.width;
        const scaleY = canvas.height / rect.height;
        const outCanvas = document.createElement('canvas');
        outCanvas.width = Math.round((box.x1 - box.x0) * scaleX);
        outCanvas.height = Math.round((box.y1 - box.y0) * scaleY);
        const octx = outCanvas.getContext('2d');
        if (octx) {
          octx.drawImage(
            canvas,
            box.x0 * scaleX,
            box.y0 * scaleY,
            (box.x1 - box.x0) * scaleX,
            (box.y1 - box.y0) * scaleY,
            0,
            0,
            outCanvas.width,
            outCanvas.height
          );
          const nx0 = box.x0 / rect.width;
          const ny0 = box.y0 / rect.height;
          const nx1 = box.x1 / rect.width;
          const ny1 = box.y1 / rect.height;
          const covered = pageSentences
            .filter((s) =>
              s.rects.some(
                (r) => r.page === pageNum && r.x + r.w >= nx0 && r.x <= nx1 && r.y + r.h >= ny0 && r.y <= ny1
              )
            )
            .map((s) => s.text_en)
            .join(' ');
          onCropCaptured(outCanvas.toDataURL('image/png'), pageNum, covered);
        }
      }
      return;
    }

    const downPos = pointerDownPosRef.current;
    pointerDownPosRef.current = null;
    const isClick = downPos && Math.hypot(e.clientX - downPos.x, e.clientY - downPos.y) < 4;

    const sel = window.getSelection();
    if (sel && !sel.isCollapsed && sel.toString().trim().length > 0 && containerRef.current) {
      const refined = extractRefinedSelection(sel, containerRef.current, pageNum);
      if (refined) {
        const matchedSentIds: string[] = [];
        for (const s of pageSentences) {
          const hit = s.rects.some((sr) => {
            if (sr.page !== pageNum) return false;
            return refined.rects.some((nr) => {
              const xOverlap = Math.min(sr.x + sr.w, nr.x + nr.w) - Math.max(sr.x, nr.x);
              const yOverlap = Math.min(sr.y + sr.h, nr.y + nr.h) - Math.max(sr.y, nr.y);
              return xOverlap > 0.015 && yOverlap > Math.min(sr.h, nr.h) * 0.4;
            });
          });
          if (hit && !matchedSentIds.includes(s.id)) {
            matchedSentIds.push(s.id);
          }
        }
        const fallbackSent = refined.rects[0]
          ? findSentenceAtPoint(
              refined.rects[0].x + refined.rects[0].w * 0.5,
              refined.rects[0].y + refined.rects[0].h * 0.5
            )
          : null;
        const sentenceId = matchedSentIds.length > 0 ? matchedSentIds.join(',') : fallbackSent?.id || '';
        const blockId =
          pageSentences.find((s) => matchedSentIds.includes(s.id))?.block_id ||
          fallbackSent?.block_id ||
          '';

        onTextSelected({
          text: refined.text,
          pageNum,
          rects: refined.rects,
          blockId,
          sentenceId,
          anchorX: refined.anchorX,
          anchorY: refined.anchorY,
          isWordOrPhrase: refined.isWordOrPhrase,
        });
        return;
      }
    }

    // 默认单击英文单词 -> 自动选中单词并弹出离线词典气泡
    if (isClick && containerRef.current) {
      const wordPicked = selectEnglishWordAtPoint(e.clientX, e.clientY, containerRef.current, pageNum);
      if (wordPicked) {
        const rect = containerRef.current.getBoundingClientRect();
        const hitSent = findSentenceAtPoint(
          (e.clientX - rect.left) / rect.width,
          (e.clientY - rect.top) / rect.height
        );
        onTextSelected({
          text: wordPicked.text,
          pageNum,
          rects: wordPicked.rects,
          blockId: hitSent?.block_id || '',
          sentenceId: hitSent?.id || '',
          anchorX: wordPicked.anchorX,
          anchorY: wordPicked.anchorY,
          isWordOrPhrase: true,
        });
      }
    }
  };

  return (
    <div
      ref={containerRef}
      data-pdf-page={pageNum}
      onMouseMove={handleMouseMove}
      onMouseLeave={() => {
        if (enableDynamicHighlight) onHoverSid(null);
      }}
      onMouseDown={handleMouseDown}
      onMouseUp={handleMouseUp}
      style={{
        position: 'relative',
        width,
        height: pageHeight,
        background: '#ffffff',
        borderRadius: 4,
        boxShadow: 'var(--shadow-paper)',
        overflow: 'hidden',
        cursor: cropMode ? 'crosshair' : 'text',
        userSelect: cropMode ? 'none' : 'text',
      }}
    >
      <canvas ref={canvasRef} style={{ display: 'block' }} />

      {/* 1. 用户持久化彩色高亮层 */}
      <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
        {pageHighlights.map((hl) =>
          hl.rects
            .filter((r) => r.page === pageNum)
            .map((r, idx) => (
              <div
                key={`${hl.id}_${idx}`}
                className={`hl-${hl.color}`}
                onMouseDown={(ev) => ev.stopPropagation()}
                onClick={(ev) => {
                  ev.stopPropagation();
                  onClickHighlight(hl, ev.clientX, ev.clientY);
                }}
                style={{
                  position: 'absolute',
                  left: `${r.x * 100}%`,
                  top: `${r.y * 100}%`,
                  width: `${r.w * 100}%`,
                  height: `${r.h * 100}%`,
                  borderRadius: 2,
                  pointerEvents: 'auto',
                  cursor: 'pointer',
                }}
                title="点击可取消高亮"
              />
            ))
        )}
      </div>

      {/* 2. 可选动态同步高光层（仅当在设置开启时响应悬停，或引用跳跃脉冲） */}
      <div style={{ position: 'absolute', inset: 0, pointerEvents: 'none' }}>
        {pageSentences.map((s) => {
          const isHovered = enableDynamicHighlight && hoveredSid === s.id;
          const isJumpPulse = jumpPulseBlockId === s.block_id;
          if (!isHovered && !isJumpPulse) return null;

          return s.rects
            .filter((r) => r.page === pageNum)
            .map((r, idx) => (
              <div
                key={`sync_${s.id}_${idx}`}
                data-pdf-sid={s.id}
                className={`pdf-sent-rect ${isHovered ? 'hovered' : ''} ${isJumpPulse ? 'jump-pulse' : ''}`}
                style={{
                  left: `${(r.x - 0.004) * 100}%`,
                  top: `${(r.y - 0.002) * 100}%`,
                  width: `${(r.w + 0.008) * 100}%`,
                  height: `${(r.h + 0.004) * 100}%`,
                }}
              />
            ));
        })}
      </div>

      {/* 3. 原生透明文本选择层 */}
      <div
        ref={textLayerRef}
        className="textLayer pdf-text-layer"
        style={{
          position: 'absolute',
          inset: 0,
          overflow: 'hidden',
          opacity: 1,
          lineHeight: 1.0,
        }}
      />

      {/* 4. 框选截图提问遮罩 */}
      {cropMode && cropRect && (
        <div
          style={{
            position: 'absolute',
            left: cropRect.x0,
            top: cropRect.y0,
            width: cropRect.x1 - cropRect.x0,
            height: cropRect.y1 - cropRect.y0,
            border: '2px solid #2dd4bf',
            background: 'rgba(45, 212, 191, 0.14)',
            pointerEvents: 'none',
          }}
        />
      )}

      <style>{`
        .pdf-text-layer span {
          position: absolute;
          white-space: pre;
          color: transparent;
          cursor: text;
          transform-origin: 0% 0%;
        }
        .pdf-text-layer ::selection {
          background: rgba(59, 130, 246, 0.35);
        }
      `}</style>
    </div>
  );
};
