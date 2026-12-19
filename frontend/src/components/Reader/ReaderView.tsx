import React, { useCallback, useEffect, useRef, useState } from 'react';
import type {
  AiContextItem,
  DictionaryResult,
  HighlightColor,
  HighlightItem,
  PageTone,
  PaperDetail,
  PersonaConfig,
  ReaderViewMode,
  SectionItem,
} from '../../types';
import { api } from '../../api/client';
import { ReaderToolbar } from './ReaderToolbar';
import { BilingualToc } from './BilingualToc';
import { SplitBilingualCanvas } from './SplitBilingualCanvas';
import { ReflowBilingualCanvas } from './ReflowBilingualCanvas';
import { SelectionPopover } from './SelectionPopover';
import { RegionAnnotatorOverlay } from './RegionAnnotatorOverlay';
import { ImageLightbox } from './ImageLightbox';
import { RightWorkspace } from '../RightPanel/RightWorkspace';
import { SidebarResizer, usePersistedWidth } from '../Common/SidebarResizer';

interface ReaderViewProps {
  paperId: string;
  paperTitleOverride?: string;
  theme: 'light' | 'dark';
  sidebarCollapsed: boolean;
  personas: PersonaConfig[];
  defaultReaderMode: ReaderViewMode;
  targetLang: string;
  enableDynamicHighlight: boolean;
  availableModelOptions: Array<{ providerId: string; providerName: string; model: string }>;
  defaultQaModel: string;
  externalJump: { page: number; blockId?: string; nonce: number } | null;
  onToggleTheme: () => void;
  onSectionsLoaded: (sections: SectionItem[]) => void;
  onPaperUpdated: () => void;
}

export const ReaderView: React.FC<ReaderViewProps> = ({
  paperId,
  paperTitleOverride,
  theme,
  sidebarCollapsed,
  personas,
  defaultReaderMode,
  targetLang,
  enableDynamicHighlight,
  availableModelOptions,
  defaultQaModel,
  externalJump,
  onToggleTheme,
  onSectionsLoaded,
  onPaperUpdated,
}) => {
  const [detail, setDetail] = useState<PaperDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [viewMode, setViewMode] = useState<ReaderViewMode>(defaultReaderMode || 'split');
  const [zoom, setZoom] = useState(1.0);
  const [transScale, setTransScale] = useState(1.0);
  const pageTone: PageTone = 'white';
  const [cropMode, setCropMode] = useState(false);
  const [editMode, setEditMode] = useState(false);
  const [rightOpen, setRightOpen] = useState(true);
  const [rightTab, setRightTab] = useState<'chat' | 'notes'>('chat');

  const tocSize = usePersistedWidth('paperlist.w.toc', 232, 176, 540);
  const rightSize = usePersistedWidth('paperlist.w.right', 380, 285, 860);
  const canvasHostRef = useRef<HTMLDivElement | null>(null);
  const lastActivityRef = useRef<number>(Date.now());

  // 可选悬停动态同步高亮（在设置中开启后启用）
  const [hoveredSid, setHoveredSid] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState(1);
  const [jumpTarget, setJumpTarget] = useState<{ page: number; blockId?: string; nonce: number } | null>(null);

  const [translating, setTranslating] = useState(false);
  const [transProgress, setTransProgress] = useState<{ done: number; total: number } | null>(null);

  const [selection, setSelection] = useState<{
    text: string;
    pageNum: number;
    rects: Array<{ page: number; x: number; y: number; w: number; h: number }>;
    blockId: string;
    sentenceId: string;
    anchorX: number;
    anchorY: number;
    isWordOrPhrase?: boolean;
  } | null>(null);
  const [snippetTranslation, setSnippetTranslation] = useState<string | null>(null);
  const [dictResult, setDictResult] = useState<DictionaryResult | null>(null);
  const [activeHighlight, setActiveHighlight] = useState<{ hl: HighlightItem; anchorX: number; anchorY: number } | null>(null);
  const [lightboxImage, setLightboxImage] = useState<{ url: string; caption?: string } | null>(null);
  const [aiContextItems, setAiContextItems] = useState<AiContextItem[]>([]);
  const [autoAskNonce, setAutoAskNonce] = useState(0);
  const [notesRefreshNonce, setNotesRefreshNonce] = useState(0);

  const progressTimerRef = useRef<number | null>(null);
  const lastSavedPctRef = useRef<number>(-1);
  const lastSavedPageRef = useRef<number>(-1);
  const maxProgressRef = useRef<number>(0);
  const selectionSeqRef = useRef<number>(0);

  const loadDetail = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getPaperDetail(paperId);
      setDetail(res);
      setCurrentPage(res.paper.last_page || 1);
      const initMax = res.paper.read_status === 'read' ? 100 : (res.paper.read_progress || 0);
      maxProgressRef.current = initMax;
      lastSavedPctRef.current = initMax;
      lastSavedPageRef.current = res.paper.last_page || 1;
      onSectionsLoaded(res.sections);
    } finally {
      setLoading(false);
    }
  }, [paperId]);

  useEffect(() => {
    selectionSeqRef.current += 1;
    setHoveredSid(null);
    setSelection(null);
    setDictResult(null);
    setActiveHighlight(null);
    void loadDetail();
  }, [loadDetail]);

  useEffect(() => {
    if (paperTitleOverride) {
      setDetail((prev) =>
        prev && prev.paper.title !== paperTitleOverride
          ? { ...prev, paper: { ...prev.paper, title: paperTitleOverride } }
          : prev
      );
    }
  }, [paperTitleOverride]);

  useEffect(() => {
    if (externalJump) {
      setJumpTarget(externalJump);
    }
  }, [externalJump]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        selectionSeqRef.current += 1;
        setSelection(null);
        setDictResult(null);
        setActiveHighlight(null);
        setCropMode(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  useEffect(() => {
    const onDocMouseDown = () => {
      selectionSeqRef.current += 1;
      setSelection(null);
      setSnippetTranslation(null);
      setDictResult(null);
      setActiveHighlight(null);
    };
    window.addEventListener('mousedown', onDocMouseDown);
    return () => window.removeEventListener('mousedown', onDocMouseDown);
  }, []);

  // 专注阅读心跳：每 15 秒检测近期活跃交互并累计真实阅读时长至生涯统计
  useEffect(() => {
    const touchActivity = () => {
      lastActivityRef.current = Date.now();
    };
    window.addEventListener('mousemove', touchActivity, { passive: true });
    window.addEventListener('keydown', touchActivity, { passive: true });
    window.addEventListener('wheel', touchActivity, { passive: true });
    const timer = window.setInterval(() => {
      if (!document.hidden && Date.now() - lastActivityRef.current < 90000) {
        void api.sendReadingHeartbeat(paperId, 15, currentPage).catch(() => {});
      }
    }, 15000);
    return () => {
      window.removeEventListener('mousemove', touchActivity);
      window.removeEventListener('keydown', touchActivity);
      window.removeEventListener('wheel', touchActivity);
      window.clearInterval(timer);
    };
  }, [paperId, currentPage]);

  const handleHoverSid = useCallback(
    (sid: string | null, leavingId?: string) => {
      if (!enableDynamicHighlight) return;
      setHoveredSid((prev) => {
        if (sid !== null) return sid;
        if (leavingId && prev !== leavingId) return prev;
        return null;
      });
    },
    [enableDynamicHighlight]
  );

  // 高水位线阅读进度：支持单页自动已读，且已读或高进度后往前翻页复盘不会倒退清零
  const handleProgressChange = useCallback(
    (pNum: number, pct: number) => {
      if (!detail) return;
      setCurrentPage(pNum);
      const rawPct = Math.max(0, Math.min(100, Math.round(pct)));
      const isDone = detail.paper.read_status === 'read' || maxProgressRef.current >= 95 || rawPct >= 95;
      const nextMaxPct = isDone ? 100 : Math.max(maxProgressRef.current, rawPct);
      const nextStatus: 'unread' | 'reading' | 'read' = isDone
        ? 'read'
        : nextMaxPct > 0
        ? 'reading'
        : detail.paper.read_status;

      maxProgressRef.current = nextMaxPct;

      if (nextMaxPct !== detail.paper.read_progress || nextStatus !== detail.paper.read_status || pNum !== detail.paper.last_page) {
        setDetail((prev) =>
          prev
            ? {
                ...prev,
                paper: {
                  ...prev.paper,
                  last_page: pNum,
                  read_progress: nextMaxPct,
                  read_status: nextStatus,
                },
              }
            : prev
        );
      }

      const needSave =
        pNum !== lastSavedPageRef.current ||
        nextMaxPct !== lastSavedPctRef.current ||
        (nextStatus === 'read' && detail.paper.read_status !== 'read') ||
        (nextStatus === 'reading' && detail.paper.read_status === 'unread');

      if (!needSave) return;

      if (progressTimerRef.current) window.clearTimeout(progressTimerRef.current);
      progressTimerRef.current = window.setTimeout(() => {
        lastSavedPageRef.current = pNum;
        lastSavedPctRef.current = nextMaxPct;
        void api
          .updatePaper(paperId, {
            last_page: pNum,
            read_progress: nextMaxPct,
            read_status: nextStatus,
          })
          .then((res) => {
            maxProgressRef.current = res.paper.read_status === 'read' ? 100 : res.paper.read_progress;
            setDetail((prev) => (prev ? { ...prev, paper: res.paper } : prev));
            onPaperUpdated();
          });
      }, 650);
    },
    [detail, onPaperUpdated, paperId]
  );

  const runTranslation = async (options: { force?: boolean; blockIds?: string[]; priorityPage?: number }) => {
    if (translating || !detail) return;
    setTranslating(true);
    setTransProgress({ done: detail.paper.translated_blocks, total: detail.paper.total_translatable_blocks });
    try {
      await api.translateStream(
        paperId,
        {
          target_lang: targetLang || 'zh',
          priority_page: options.priorityPage ?? currentPage,
          force_retranslate: Boolean(options.force),
          block_ids: options.blockIds,
        },
        (ev) => {
          if (ev.type === 'start') {
            setTransProgress({ done: Number(ev.done || 0), total: Number(ev.total || 0) });
          } else if (ev.type === 'progress') {
            setTransProgress({ done: Number(ev.done || 0), total: Number(ev.total || 0) });
            const updates = (ev.blocks || []) as Array<{
              block_id: string;
              text_zh: string;
              sentences: Array<{ id: string; text_zh: string }>;
            }>;
            setDetail((prev) => {
              if (!prev) return prev;
              const mapUpd = new Map(updates.map((u) => [u.block_id, u]));
              const nextBlocks = prev.blocks.map((b) => {
                const u = mapUpd.get(b.id);
                if (!u) return b;
                const sMap = new Map(u.sentences.map((s) => [s.id, s.text_zh]));
                return {
                  ...b,
                  text_zh: u.text_zh,
                  sentences: b.sentences.map((s) => ({ ...s, text_zh: sMap.get(s.id) || s.text_zh })),
                };
              });
              const allSents = nextBlocks.flatMap((b) => b.sentences);
              return { ...prev, blocks: nextBlocks, sentences: allSents };
            });
          } else if (ev.type === 'error') {
            alert(`翻译中断：${ev.message}`);
          }
        }
      );
      await loadDetail();
      onPaperUpdated();
    } catch (e) {
      alert(`翻译失败：${e instanceof Error ? e.message : '未知错误'}`);
    } finally {
      setTranslating(false);
    }
  };

  const handleTextSelected = async (info: {
    text: string;
    pageNum: number;
    rects: Array<{ page: number; x: number; y: number; w: number; h: number }>;
    blockId: string;
    sentenceId: string;
    anchorX: number;
    anchorY: number;
    isWordOrPhrase: boolean;
  }) => {
    const seq = ++selectionSeqRef.current;
    let resolvedDict: DictionaryResult | null = null;
    if (info.isWordOrPhrase) {
      try {
        resolvedDict = await api.lookupWord(info.text);
      } catch {
        resolvedDict = null;
      }
    }
    if (seq !== selectionSeqRef.current) return;
    setActiveHighlight(null);
    setSnippetTranslation(null);
    setDictResult(resolvedDict);
    setSelection(info);
  };

  const handleCreateHighlight = async (color: HighlightColor, noteText = '') => {
    if (!selection) return;
    const res = await api.createHighlight(paperId, {
      block_id: selection.blockId,
      sentence_id: selection.sentenceId,
      page_num: selection.pageNum,
      rects: selection.rects,
      selected_text: selection.text,
      color,
      note_text: noteText,
    });
    setDetail((prev) => (prev ? { ...prev, highlights: [...prev.highlights, res.highlight] } : prev));
    setSelection(null);
    setDictResult(null);
    window.getSelection()?.removeAllRanges();
  };

  const handleDeleteHighlight = async (hlId: string) => {
    await api.deleteHighlight(hlId);
    setDetail((prev) => (prev ? { ...prev, highlights: prev.highlights.filter((h) => h.id !== hlId) } : prev));
    setActiveHighlight(null);
  };

  if (loading || !detail) {
    return (
      <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
        正在加载论文排版与双语坐标...
      </div>
    );
  }

  return (
    <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, minHeight: 0 }}>
      <ReaderToolbar
        paper={detail.paper}
        viewMode={viewMode}
        zoom={zoom}
        transScale={transScale}
        theme={theme}
        cropMode={cropMode}
        editMode={editMode}
        rightPanelOpen={rightOpen}
        translating={translating}
        transProgress={transProgress}
        onChangeViewMode={setViewMode}
        onChangeZoom={setZoom}
        onChangeTransScale={setTransScale}
        onToggleTheme={onToggleTheme}
        onToggleCropMode={() => {
          selectionSeqRef.current += 1;
          setSelection(null);
          setDictResult(null);
          setCropMode((v) => !v);
        }}
        onToggleEditMode={() => setEditMode((v) => !v)}
        onToggleRightPanel={() => setRightOpen((v) => !v)}
        onStartTranslate={(force) => void runTranslation({ force })}
        onToggleReadStatus={() => {
          const isRead = detail.paper.read_status === 'read';
          const nextStatus = isRead ? 'reading' : 'read';
          const curPagePct = Math.min(
            90,
            Math.max(5, Math.round((currentPage / Math.max(1, detail.paper.page_count)) * 100))
          );
          const nextPct = isRead ? curPagePct : 100;
          if (progressTimerRef.current) window.clearTimeout(progressTimerRef.current);
          maxProgressRef.current = nextPct;
          lastSavedPctRef.current = nextPct;
          void api
            .updatePaper(paperId, {
              read_status: nextStatus,
              read_progress: nextPct,
              allow_progress_decrease: true,
            })
            .then((res) => {
              maxProgressRef.current = res.paper.read_status === 'read' ? 100 : res.paper.read_progress;
              setDetail((prev) => (prev ? { ...prev, paper: res.paper } : prev));
              onPaperUpdated();
            });
        }}
      />

      <div style={{ flex: 1, display: 'flex', minWidth: 0, minHeight: 0 }}>
        {!sidebarCollapsed && (
          <>
            <BilingualToc
              width={tocSize.width}
              paperTitle={detail.paper.title}
              sections={detail.sections}
              currentPage={currentPage}
              pageCount={detail.paper.page_count}
              readProgress={
                detail.paper.read_status === 'read'
                  ? 100
                  : Math.max(
                      detail.paper.read_progress || 0,
                      Math.round((currentPage / Math.max(1, detail.paper.page_count)) * 100)
                    )
              }
              activeBlockId={jumpTarget?.blockId || null}
              onSelectSection={(sec) =>
                setJumpTarget({ page: sec.page_num, blockId: sec.block_id, nonce: Date.now() })
              }
            />
            <SidebarResizer
              direction="left"
              currentWidth={tocSize.width}
              onChangeWidth={tocSize.updateWidth}
              onResetWidth={tocSize.resetWidth}
            />
          </>
        )}

        <div
          ref={canvasHostRef}
          style={{ flex: 1, minWidth: 0, minHeight: 0, display: 'flex', position: 'relative' }}
        >
          {viewMode === 'reflow' ? (
            <ReflowBilingualCanvas
              paper={detail.paper}
              blocks={detail.blocks}
              highlights={detail.highlights}
              transScale={transScale}
              pageTone={pageTone}
              editMode={editMode}
              hoveredSid={hoveredSid}
              enableDynamicHighlight={enableDynamicHighlight}
              jumpTarget={jumpTarget}
              onHoverSid={handleHoverSid}
              onProgressChange={handleProgressChange}
              onOpenImage={(url, caption) => setLightboxImage({ url, caption })}
              onRefreshPaper={loadDetail}
              onSummaryGenerated={(summary) =>
                setDetail((prev) => (prev ? { ...prev, paper: { ...prev.paper, summary } } : prev))
              }
              onClickHighlight={(hl, x, y) => {
                setSelection(null);
                setDictResult(null);
                setActiveHighlight({ hl, anchorX: x, anchorY: y });
              }}
              onTextSelected={(info) => void handleTextSelected(info)}
            />
          ) : (
            <SplitBilingualCanvas
              paperId={paperId}
              pageCount={detail.paper.page_count}
              isPaperTranslated={detail.paper.translation_status === 'done'}
              viewMode={viewMode}
              blocks={detail.blocks}
              sentences={detail.sentences}
              highlights={detail.highlights}
              zoom={zoom}
              transScale={transScale}
              pageTone={pageTone}
              cropMode={cropMode}
              hoveredSid={hoveredSid}
              enableDynamicHighlight={enableDynamicHighlight}
              jumpTarget={jumpTarget}
              onHoverSid={handleHoverSid}
              onProgressChange={handleProgressChange}
              onTranslatePage={(pNum, blockIds) => void runTranslation({ priorityPage: pNum, blockIds })}
              onOpenImage={(url, caption) => setLightboxImage({ url, caption })}
              onTextSelected={(info) => void handleTextSelected(info)}
              onClickHighlight={(hl, x, y) => {
                setSelection(null);
                setDictResult(null);
                setActiveHighlight({ hl, anchorX: x, anchorY: y });
              }}
              onCropCaptured={(dataUrl, pageNum, coveredText) => {
                setCropMode(false);
                setAiContextItems((prev) => [
                  ...prev,
                  {
                    id: `ctx_${Date.now()}`,
                    text: coveredText,
                    pageNum,
                    imageDataUrl: dataUrl,
                  },
                ]);
                setRightOpen(true);
                setRightTab('chat');
              }}
            />
          )}

          <RegionAnnotatorOverlay
            active={cropMode}
            hostRef={canvasHostRef}
            sentences={detail.sentences}
            currentPage={currentPage}
            onExit={() => setCropMode(false)}
            onAddContext={(item) => {
              setAiContextItems((prev) => [
                ...prev,
                {
                  id: `ctx_${Date.now()}`,
                  pageNum: item.pageNum,
                  blockId: item.blockId,
                  text: item.text,
                  comment: item.comment,
                  imageDataUrl: item.imageDataUrl,
                },
              ]);
              setRightOpen(true);
              setRightTab('chat');
            }}
            onAskNow={(item) => {
              setAiContextItems((prev) => [
                ...prev,
                {
                  id: `ctx_${Date.now()}`,
                  pageNum: item.pageNum,
                  blockId: item.blockId,
                  text: item.text,
                  comment: item.comment,
                  imageDataUrl: item.imageDataUrl,
                },
              ]);
              setRightOpen(true);
              setRightTab('chat');
              setAutoAskNonce((n) => n + 1);
            }}
          />
        </div>

        {rightOpen && (
          <>
            <SidebarResizer
              direction="right"
              currentWidth={rightSize.width}
              onChangeWidth={rightSize.updateWidth}
              onResetWidth={rightSize.resetWidth}
            />
            <RightWorkspace
              width={rightSize.width}
              paperId={paperId}
              activeTab={rightTab}
              personas={personas}
              availableModelOptions={availableModelOptions}
              defaultQaModel={defaultQaModel}
              highlights={detail.highlights}
              contextItems={aiContextItems}
              autoAskNonce={autoAskNonce}
              notesRefreshNonce={notesRefreshNonce}
              onChangeTab={setRightTab}
              onClose={() => setRightOpen(false)}
              onRemoveContextItem={(id) =>
                setAiContextItems((prev) => prev.filter((item) => item.id !== id))
              }
              onClearContextItems={() => setAiContextItems([])}
              onJumpCitation={(page, blockId) =>
                setJumpTarget({ page, blockId, nonce: Date.now() })
              }
              onDeleteHighlight={handleDeleteHighlight}
              onOpenImage={(url, caption) => setLightboxImage({ url, caption })}
              onNoteUpdated={() => setNotesRefreshNonce((n) => n + 1)}
            />
          </>
        )}
      </div>

      <SelectionPopover
        selection={selection}
        dictResult={dictResult}
        activeHighlight={activeHighlight}
        snippetTranslation={snippetTranslation}
        onHighlight={(c) => void handleCreateHighlight(c)}
        onTranslateSnippet={async () => {
          if (!selection) return;
          setSnippetTranslation('翻译中...');
          try {
            const res = await api.translateSnippet(selection.text, targetLang || 'zh');
            setSnippetTranslation(res.translation);
          } catch (e) {
            setSnippetTranslation(`失败：${e instanceof Error ? e.message : '未配置模型'}`);
          }
        }}
        onAddToContext={() => {
          if (!selection) return;
          setAiContextItems((prev) => [
            ...prev,
            {
              id: `ctx_${Date.now()}`,
              text: selection.text,
              pageNum: selection.pageNum,
              blockId: selection.blockId,
            },
          ]);
          setRightOpen(true);
          setRightTab('chat');
          setSelection(null);
          setDictResult(null);
        }}
        onAskAi={() => {
          if (!selection) return;
          setAiContextItems((prev) => [
            ...prev,
            {
              id: `ctx_${Date.now()}`,
              text: selection.text,
              pageNum: selection.pageNum,
              blockId: selection.blockId,
            },
          ]);
          setRightOpen(true);
          setRightTab('chat');
          setSelection(null);
          setDictResult(null);
        }}
        onSaveNote={async (noteText) => {
          await handleCreateHighlight('teal', noteText);
          setRightOpen(true);
          setRightTab('notes');
        }}
        onDeleteHighlight={(id) => void handleDeleteHighlight(id)}
        onClose={() => {
          selectionSeqRef.current += 1;
          setSelection(null);
          setSnippetTranslation(null);
          setDictResult(null);
          setActiveHighlight(null);
        }}
      />

      <ImageLightbox image={lightboxImage} onClose={() => setLightboxImage(null)} />
    </div>
  );
};
