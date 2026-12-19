import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import * as pdfjsLib from 'pdfjs-dist';
import type { ContentBlock, HighlightItem, PageTone, ReaderViewMode, SentenceUnit } from '../../types';
import { PdfPageRenderer } from './PdfPageRenderer';
import { TranslatedPageCard } from './TranslatedPageCard';

interface SplitBilingualCanvasProps {
  paperId: string;
  pageCount: number;
  isPaperTranslated?: boolean;
  viewMode: ReaderViewMode;
  blocks: ContentBlock[];
  sentences: SentenceUnit[];
  highlights: HighlightItem[];
  zoom: number;
  transScale: number;
  pageTone: PageTone;
  cropMode: boolean;
  hoveredSid: string | null;
  enableDynamicHighlight: boolean;
  jumpTarget: { page: number; blockId?: string; nonce: number } | null;
  onHoverSid: (sid: string | null, leavingId?: string) => void;
  onProgressChange: (pageNum: number, pct: number) => void;
  onTranslatePage?: (pageNum: number, blockIds: string[]) => void;
  onOpenImage: (url: string, caption?: string) => void;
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
}

export const SplitBilingualCanvas: React.FC<SplitBilingualCanvasProps> = ({
  paperId,
  pageCount,
  isPaperTranslated = false,
  viewMode,
  blocks,
  sentences,
  highlights,
  zoom,
  transScale,
  pageTone,
  cropMode,
  hoveredSid,
  enableDynamicHighlight,
  jumpTarget,
  onHoverSid,
  onProgressChange,
  onTranslatePage,
  onOpenImage,
  onTextSelected,
  onClickHighlight,
  onCropCaptured,
}) => {
  const scrollContainerRef = useRef<HTMLDivElement | null>(null);
  const [pdfDoc, setPdfDoc] = useState<pdfjsLib.PDFDocumentProxy | null>(null);
  const [containerWidth, setContainerWidth] = useState(900);
  const [pageHeights, setPageHeights] = useState<Record<number, number>>({});
  const [pulseBlockId, setPulseBlockId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setPdfDoc(null);
    const task = pdfjsLib.getDocument(`/api/papers/${paperId}/pdf`);
    task.promise
      .then((doc) => {
        if (!cancelled) setPdfDoc(doc);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
      void task.destroy();
    };
  }, [paperId]);

  useEffect(() => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const obs = new ResizeObserver((entries) => {
      for (const entry of entries) {
        setContainerWidth(entry.contentRect.width);
      }
    });
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  const handleMeasuredHeight = useCallback((pageNum: number, h: number) => {
    setPageHeights((prev) => (prev[pageNum] === h ? prev : { ...prev, [pageNum]: h }));
  }, []);

  useEffect(() => {
    if (!jumpTarget || !scrollContainerRef.current) return;
    const container = scrollContainerRef.current;
    let targetEl: Element | null = null;
    if (jumpTarget.blockId) {
      targetEl = container.querySelector(`[data-block-id="${jumpTarget.blockId}"]`);
    }
    if (!targetEl) {
      targetEl = container.querySelector(`[data-page-row="${jumpTarget.page}"]`);
    }
    if (targetEl) {
      targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
      if (jumpTarget.blockId) {
        setPulseBlockId(jumpTarget.blockId);
        const timer = window.setTimeout(() => setPulseBlockId(null), 2600);
        return () => window.clearTimeout(timer);
      }
    }
  }, [jumpTarget]);

  const computeAndReportProgress = useCallback(() => {
    const container = scrollContainerRef.current;
    if (!container) return;

    const rows = Array.from(container.querySelectorAll('[data-page-row]'));
    const cTop = container.getBoundingClientRect().top;
    let closestPage = 1;
    let bestDist = Infinity;
    for (const r of rows) {
      const rect = r.getBoundingClientRect();
      const dist = Math.abs(rect.top - cTop - 80);
      if (dist < bestDist) {
        bestDist = dist;
        closestPage = Number(r.getAttribute('data-page-row') || 1);
      }
    }

    const maxScroll = Math.max(0, container.scrollHeight - container.clientHeight);
    let pct = 10;
    if (maxScroll <= 24) {
      // 单页短文档无需滚动即可完整看完
      pct = 100;
    } else if (container.scrollTop >= maxScroll - 36) {
      pct = 100;
    } else {
      const scrollRatio = container.scrollTop / maxScroll;
      pct = Math.max(1, Math.min(99, Math.round(scrollRatio * 100)));
    }
    onProgressChange(closestPage, pct);
  }, [onProgressChange]);

  // 初始渲染停留 1.8 秒后自动判定是否已完整阅读（覆盖只有一页且一屏装下的文档）
  useEffect(() => {
    const timer = window.setTimeout(() => {
      computeAndReportProgress();
    }, 1800);
    return () => window.clearTimeout(timer);
  }, [paperId, pageHeights, computeAndReportProgress]);

  const baseSingleWidth =
    viewMode === 'split'
      ? Math.max(320, Math.min(620, Math.floor((containerWidth - 52) / 2)))
      : Math.max(420, Math.min(780, Math.floor(containerWidth - 56)));
  const pageWidth = Math.round(baseSingleWidth * zoom);
  const pages = Array.from({ length: Math.max(1, pageCount) }, (_, i) => i + 1);

  // 预按页分组，避免每页渲染重复全量过滤
  const blocksByPage = useMemo(() => {
    const map: Record<number, ContentBlock[]> = {};
    for (const b of blocks) {
      (map[b.page_num] ||= []).push(b);
    }
    return map;
  }, [blocks]);

  const sentencesByPage = useMemo(() => {
    const map: Record<number, SentenceUnit[]> = {};
    for (const s of sentences) {
      const seenPages = new Set<number>();
      for (const r of s.rects) {
        if (!seenPages.has(r.page)) {
          seenPages.add(r.page);
          (map[r.page] ||= []).push(s);
        }
      }
    }
    return map;
  }, [sentences]);

  const highlightsByPage = useMemo(() => {
    const map: Record<number, HighlightItem[]> = {};
    for (const h of highlights) {
      const seenPages = new Set<number>([h.page_num]);
      for (const r of h.rects) seenPages.add(r.page);
      for (const p of seenPages) {
        (map[p] ||= []).push(h);
      }
    }
    return map;
  }, [highlights]);

  return (
    <div
      ref={scrollContainerRef}
      onScroll={computeAndReportProgress}
      style={{
        flex: 1,
        overflow: 'auto',
        background: 'var(--bg-reader-stage)',
        padding: '16px 14px 48px',
      }}
    >
      <div
        style={{
          display: 'flex',
          flexDirection: 'column',
          alignItems: 'center',
          gap: 18,
          minWidth: viewMode === 'split' ? pageWidth * 2 + 24 : pageWidth,
        }}
      >
        {pages.map((pNum) => {
          const pageBlocks = blocksByPage[pNum] || [];
          const pageSentences = sentencesByPage[pNum] || [];
          const pageHighlights = highlightsByPage[pNum] || [];
          const priorityRender =
            pNum <= 2 || Boolean(jumpTarget && Math.abs(jumpTarget.page - pNum) <= 1);

          return (
            <div
              key={pNum}
              data-page-row={pNum}
              style={{
                display: 'flex',
                alignItems: 'flex-start',
                justifyContent: 'center',
                gap: 14,
              }}
            >
              {(viewMode === 'split' || viewMode === 'original') && (
                <PdfPageRenderer
                  pdfDoc={pdfDoc}
                  pageNum={pNum}
                  width={pageWidth}
                  priorityRender={priorityRender}
                  pageSentences={pageSentences}
                  pageHighlights={pageHighlights}
                  hoveredSid={hoveredSid}
                  enableDynamicHighlight={enableDynamicHighlight}
                  cropMode={cropMode}
                  jumpPulseBlockId={pulseBlockId}
                  onHoverSid={onHoverSid}
                  onTextSelected={onTextSelected}
                  onClickHighlight={onClickHighlight}
                  onCropCaptured={onCropCaptured}
                  onMeasuredHeight={handleMeasuredHeight}
                />
              )}

              {(viewMode === 'split' || viewMode === 'translated') && (
                <TranslatedPageCard
                  pageNum={pNum}
                  blocks={pageBlocks}
                  highlights={pageHighlights}
                  width={pageWidth}
                  minHeight={pageHeights[pNum]}
                  transScale={transScale}
                  pageTone={pageTone}
                  isPaperTranslated={isPaperTranslated}
                  hoveredSid={hoveredSid}
                  enableDynamicHighlight={enableDynamicHighlight}
                  jumpPulseBlockId={pulseBlockId}
                  onHoverSid={onHoverSid}
                  onOpenImage={onOpenImage}
                  onTranslatePage={onTranslatePage}
                  onClickHighlight={onClickHighlight}
                  onTextSelected={(info) => onTextSelected({ ...info, rects: [] })}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
};
