import React, { Suspense, lazy, useCallback, useEffect, useState } from 'react';
import { MotionConfig } from 'framer-motion';
import { GlassSystemProvider } from 'open-glass-ui';
import type { AppSettings, FolderItem, MainTab, Paper, SectionItem } from './types';
import { api, nativeSetAppearance } from './api/client';
import { TopTitleBar } from './components/TopTitleBar';
import { LeftNavRail } from './components/LeftNavRail';
import { CommandPalette } from './components/CommandPalette';
import { LibraryView } from './components/Library/LibraryView';

const ReaderView = lazy(() => import('./components/Reader/ReaderView').then((m) => ({ default: m.ReaderView })));
const DiscoverView = lazy(() => import('./components/Discover/DiscoverView').then((m) => ({ default: m.DiscoverView })));
const CareerView = lazy(() => import('./components/Career/CareerView').then((m) => ({ default: m.CareerView })));
const SettingsModal = lazy(() => import('./components/Settings/SettingsModal').then((m) => ({ default: m.SettingsModal })));

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<MainTab>('library');
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);

  // 论文库 & 文件夹状态
  const [papers, setPapers] = useState<Paper[]>([]);
  const [allPapersCache, setAllPapersCache] = useState<Paper[]>([]);
  const [continueReading, setContinueReading] = useState<Paper | null>(null);
  const [collectionCounts, setCollectionCounts] = useState<Record<string, number>>({});
  const [folders, setFolders] = useState<FolderItem[]>([]);
  const [unclassifiedCount, setUnclassifiedCount] = useState(0);
  const [tags, setTags] = useState<Array<{ name: string; count: number }>>([]);

  const [collection, setCollection] = useState('all');
  const [selectedFolderId, setSelectedFolderId] = useState<string | null>(null);
  const [selectedTag, setSelectedTag] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState('recent');
  const [searchQuery, setSearchQuery] = useState('');

  // 多标签页已打开论文
  const [openTabs, setOpenTabs] = useState<Paper[]>([]);
  const [activePaperId, setActivePaperId] = useState<string | null>(null);
  const [activeSections, setActiveSections] = useState<SectionItem[]>([]);
  const [externalJump, setExternalJump] = useState<{ page: number; blockId?: string; nonce: number } | null>(null);

  // 弹窗状态
  const [cmdOpen, setCmdOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [discoverInitialQuery, setDiscoverInitialQuery] = useState('');

  const refreshLibrary = useCallback(async () => {
    const hasFilter = Boolean(selectedFolderId || selectedTag || collection !== 'all' || searchQuery);
    const [libRes, folderRes, fullLibRes] = await Promise.all([
      api.listLibrary({
        collection,
        folder_id: selectedFolderId,
        tag: selectedTag,
        q: searchQuery,
        sort: sortBy,
      }),
      api.listFolders(),
      hasFilter ? api.listLibrary({ collection: 'all', sort: sortBy }) : Promise.resolve(null),
    ]);
    setPapers(libRes.papers);
    setContinueReading(libRes.continue_reading);
    setCollectionCounts(libRes.collection_counts);
    setTags(libRes.tags);
    setFolders(folderRes.folders);
    setUnclassifiedCount(folderRes.unclassified_count);

    const fullPapers = fullLibRes ? fullLibRes.papers : libRes.papers;
    setAllPapersCache(fullPapers);

    // 同步已打开标签页中的最新标题、作者与状态，避免顶部检索栏或标签页残留旧错误名字
    const latestMap = new Map(fullPapers.map((p) => [p.id, p]));
    setOpenTabs((prev) => prev.filter((t) => latestMap.has(t.id)).map((t) => latestMap.get(t.id)!));
  }, [collection, selectedFolderId, selectedTag, searchQuery, sortBy]);

  useEffect(() => {
    void refreshLibrary();
  }, [refreshLibrary]);

  useEffect(() => {
    api.getSettings().then((s) => {
      setSettings(s);
      const t = s.general.theme === 'light' ? 'light' : 'dark';
      document.body.setAttribute('data-theme', t);
      nativeSetAppearance(t);
    });
  }, []);

  const activeAppearance: 'light' | 'dark' = settings?.general.theme === 'light' ? 'light' : 'dark';
  const glassOpacity = Math.max(15, Math.min(95, settings?.general.glass_opacity ?? 52));

  useEffect(() => {
    document.body.setAttribute('data-theme', activeAppearance);
    nativeSetAppearance(activeAppearance);
  }, [activeAppearance]);

  const handleToggleTheme = useCallback(() => {
    const nextTheme: 'light' | 'dark' = activeAppearance === 'light' ? 'dark' : 'light';
    document.body.setAttribute('data-theme', nextTheme);
    nativeSetAppearance(nextTheme);
    setSettings((prev) =>
      prev
        ? {
            ...prev,
            general: {
              ...prev.general,
              theme: nextTheme,
            },
          }
        : prev
    );
    if (settings) {
      void api
        .updateSettingsSection('general', { ...settings.general, theme: nextTheme })
        .catch(() => {
          /* ignore */
        });
    }
  }, [activeAppearance, settings]);

  useEffect(() => {
    const ratio = glassOpacity / 100;
    document.documentElement.style.setProperty('--glass-opacity', ratio.toFixed(2));
    document.documentElement.style.setProperty('--glass-blur-px', `${Math.round(14 + ratio * 18)}px`);
  }, [glassOpacity]);

  // 支持 URL 参数 ?paper=... 直接打开指定论文（多窗口对比阅读或 Finder 双击）
  useEffect(() => {
    const sp = new URLSearchParams(window.location.search);
    const pid = sp.get('paper');
    if (pid) {
      void handleOpenPaper(pid);
    }
  }, []);

  // 全局快捷键 ⌘K 打开命令面板
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCmdOpen((v) => !v);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // 供 macOS Swift 原生壳在双击外部 PDF 打开时直接切换论文
  useEffect(() => {
    (window as unknown as { __paperlistOpenPaper?: (id: string) => void }).__paperlistOpenPaper = (id: string) => {
      void refreshLibrary();
      void handleOpenPaper(id);
    };
  }, [refreshLibrary]);

  const handleOpenPaper = async (paperId: string) => {
    let target = allPapersCache.find((p) => p.id === paperId) || papers.find((p) => p.id === paperId);
    if (!target) {
      try {
        const detail = await api.getPaperDetail(paperId);
        target = detail.paper;
      } catch {
        return;
      }
    }
    setOpenTabs((prev) => (prev.some((x) => x.id === target!.id) ? prev : [...prev, target!]));
    setActivePaperId(target.id);
    setActiveTab('reader');
  };

  const handleCloseTab = (paperId: string) => {
    setOpenTabs((prev) => {
      const next = prev.filter((x) => x.id !== paperId);
      if (activePaperId === paperId) {
        if (next.length > 0) {
          setActivePaperId(next[next.length - 1].id);
        } else {
          setActivePaperId(null);
          setActiveTab('library');
        }
      }
      return next;
    });
  };

  // 汇总全部可用模型选项供右侧对话栏下拉选取
  const availableModelOptions: Array<{ providerId: string; providerName: string; model: string }> = [];
  if (settings) {
    for (const p of settings.providers) {
      if (p.configured) {
        for (const m of p.models) {
          availableModelOptions.push({ providerId: p.id, providerName: p.name, model: m });
        }
      }
    }
    for (const g of settings.gateways) {
      for (const m of g.models) {
        availableModelOptions.push({ providerId: g.id, providerName: g.name, model: m });
      }
    }
    for (const lm of settings.local_models) {
      for (const m of lm.models) {
        availableModelOptions.push({ providerId: lm.id, providerName: lm.name, model: m });
      }
    }
  }

  return (
    <GlassSystemProvider
      renderer="auto"
      design="liquid"
      toasts={false}
      theme={{
        appearance: activeAppearance,
        defaultAppearance: 'dark',
        theme: {
          preset: 'cobalt',
          glass: {
            opacity: Math.max(0.22, Math.min(1.15, (glassOpacity / 100) * 1.15)),
            blur: Math.max(0.55, Math.min(1.25, 0.55 + (glassOpacity / 100) * 0.7)),
            saturation: 1.45,
            brightness: activeAppearance === 'dark' ? 1.08 : 1.02,
            rim: 0.28,
            highlight: 0.32,
            lensing: 0.72,
          },
          radius: 'balanced',
          contrast: 'high',
        },
        style: { width: '100%', height: '100%' },
      }}
    >
      <MotionConfig reducedMotion="user">
        <div className="app-shell-glass">
      <TopTitleBar
        openTabs={openTabs}
        activePaperId={activeTab === 'reader' ? activePaperId : null}
        onSelectTab={(pid) => {
          setActivePaperId(pid);
          setActiveTab('reader');
        }}
        onCloseTab={handleCloseTab}
        onOpenCommandPalette={() => setCmdOpen(true)}
        onGoLibrary={() => setActiveTab('library')}
      />

      <div style={{ flex: 1, display: 'flex', minWidth: 0, minHeight: 0 }}>
        <LeftNavRail
          activeTab={activeTab}
          hasActivePaper={Boolean(activePaperId)}
          sidebarCollapsed={sidebarCollapsed}
          onSelectTab={(tab) => {
            if (tab === 'reader' && !activePaperId) {
              if (continueReading) {
                void handleOpenPaper(continueReading.id);
                return;
              }
              if (papers.length > 0) {
                void handleOpenPaper(papers[0].id);
                return;
              }
            }
            setActiveTab(tab);
          }}
          onOpenSettings={() => setSettingsOpen(true)}
          onToggleSidebar={() => setSidebarCollapsed((v) => !v)}
        />

        {activeTab === 'library' && (
          <LibraryView
            papers={papers}
            continueReading={continueReading}
            collectionCounts={collectionCounts}
            folders={folders}
            unclassifiedCount={unclassifiedCount}
            tags={tags}
            collection={collection}
            selectedFolderId={selectedFolderId}
            selectedTag={selectedTag}
            sortBy={sortBy}
            searchQuery={searchQuery}
            sidebarCollapsed={sidebarCollapsed}
            onChangeCollection={(col) => {
              setSelectedFolderId(null);
              setSelectedTag(null);
              setCollection(col);
            }}
            onChangeFolder={(fid) => {
              setCollection('all');
              setSelectedTag(null);
              setSelectedFolderId(fid);
            }}
            onChangeTag={(tag) => {
              setCollection('all');
              setSelectedFolderId(null);
              setSelectedTag(tag);
            }}
            onChangeSort={setSortBy}
            onChangeSearch={setSearchQuery}
            onRefreshLibrary={refreshLibrary}
            onOpenPaper={(pid) => void handleOpenPaper(pid)}
          />
        )}

        {activeTab === 'reader' && activePaperId && (
          <Suspense
            fallback={
              <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
                正在加载论文阅读器...
              </div>
            }
          >
            <ReaderView
              key={activePaperId}
              paperId={activePaperId}
              paperTitleOverride={
                allPapersCache.find((p) => p.id === activePaperId)?.title ||
                openTabs.find((p) => p.id === activePaperId)?.title
              }
              theme={activeAppearance}
              sidebarCollapsed={sidebarCollapsed}
              personas={settings?.personas || []}
              defaultReaderMode={settings?.general.default_reader_mode || 'split'}
              targetLang={settings?.general.target_lang || 'zh'}
              enableDynamicHighlight={Boolean(settings?.general.enable_dynamic_highlight)}
              availableModelOptions={availableModelOptions}
              defaultQaModel={settings?.model_routing.qa_model || availableModelOptions[0]?.model || ''}
              externalJump={externalJump}
              onToggleTheme={handleToggleTheme}
              onSectionsLoaded={setActiveSections}
              onPaperUpdated={() => void refreshLibrary()}
            />
          </Suspense>
        )}

        {activeTab === 'reader' && !activePaperId && (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
            请先从左侧「论文库」选择或导入一篇 PDF 文献。
          </div>
        )}

        {activeTab === 'discover' && (
          <Suspense
            fallback={
              <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
                正在加载检索工作台...
              </div>
            }
          >
            <DiscoverView
              folders={folders}
              initialQuery={discoverInitialQuery}
              onConsumeInitialQuery={() => setDiscoverInitialQuery('')}
              onPaperImported={(pid) => {
                void refreshLibrary();
                void handleOpenPaper(pid);
              }}
            />
          </Suspense>
        )}

        {activeTab === 'career' && (
          <Suspense
            fallback={
              <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
                正在加载阅读生涯统计...
              </div>
            }
          >
            <CareerView
              appearance={activeAppearance}
              onOpenPaper={(pid) => void handleOpenPaper(pid)}
              onFilterLibraryByKeyword={(kw) => {
                setCollection('all');
                setSelectedFolderId(null);
                setSelectedTag(null);
                setSearchQuery(kw);
                setActiveTab('library');
              }}
              onSearchDiscover={(kw) => {
                setDiscoverInitialQuery(kw);
                setActiveTab('discover');
              }}
            />
          </Suspense>
        )}
      </div>

      <CommandPalette
        open={cmdOpen}
        papers={allPapersCache.length > 0 ? allPapersCache : papers}
        folders={folders}
        activePaperId={activePaperId}
        sections={activeSections}
        onClose={() => setCmdOpen(false)}
        onOpenPaper={(pid) => void handleOpenPaper(pid)}
        onSelectFolder={(fid) => {
          setSelectedFolderId(fid);
          setActiveTab('library');
        }}
        onJumpSection={(sec) => {
          setActiveTab('reader');
          setExternalJump({ page: sec.page_num, blockId: sec.block_id, nonce: Date.now() });
        }}
        onOpenSettings={() => setSettingsOpen(true)}
      />

      {settingsOpen && (
        <Suspense fallback={null}>
          <SettingsModal
            open={settingsOpen}
            onClose={() => setSettingsOpen(false)}
            onSettingsChanged={(s) => {
              setSettings(s);
              document.body.setAttribute('data-theme', s.general.theme || 'dark');
            }}
          />
        </Suspense>
      )}
        </div>
      </MotionConfig>
    </GlassSystemProvider>
  );
};
