import React, { useEffect, useMemo, useState } from 'react';
import { motion } from 'framer-motion';
import {
  Check,
  Clock,
  Copy,
  Download,
  ExternalLink,
  FileCheck2,
  FileText,
  FolderOpen,
  Globe,
  Search,
  X,
} from 'lucide-react';
import type { DiscoverPaper, FolderItem } from '../../types';
import { api, nativeOpenExternal } from '../../api/client';

interface DiscoverViewProps {
  folders: FolderItem[];
  initialQuery?: string;
  onConsumeInitialQuery?: () => void;
  onPaperImported: (paperId: string) => void;
}

type DiscoverSource = 'all' | 'google_scholar' | 'cnki' | 'arxiv' | 's2' | 'pubmed';
type SortMode = 'relevance' | 'year' | 'citations';

const SOURCES: Array<{ id: DiscoverSource; label: string }> = [
  { id: 'all', label: '全部来源' },
  { id: 'google_scholar', label: '谷歌学术' },
  { id: 'cnki', label: '中国知网 (中文)' },
  { id: 'arxiv', label: 'arXiv 预印本' },
  { id: 's2', label: 'Semantic Scholar' },
  { id: 'pubmed', label: 'PubMed 生物医学' },
];

const HISTORY_KEY = 'paperlist.discover.history';

export const DiscoverView: React.FC<DiscoverViewProps> = ({
  folders,
  initialQuery,
  onConsumeInitialQuery,
  onPaperImported,
}) => {
  const [query, setQuery] = useState('');
  const [source, setSource] = useState<DiscoverSource>('all');
  const [sortMode, setSortMode] = useState<SortMode>('relevance');
  const [onlyOpenPdf, setOnlyOpenPdf] = useState(false);
  const [results, setResults] = useState<DiscoverPaper[]>([]);
  const [searching, setSearching] = useState(false);
  const [importingId, setImportingId] = useState<string | null>(null);
  const [targetFolderId, setTargetFolderId] = useState<string>('');
  const [hasSearched, setHasSearched] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [copiedBib, setCopiedBib] = useState(false);
  const [history, setHistory] = useState<string[]>(() => {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      return raw ? (JSON.parse(raw) as string[]).slice(0, 6) : [];
    } catch {
      return [];
    }
  });

  const pushHistory = (term: string) => {
    const clean = term.trim();
    if (!clean) return;
    setHistory((prev) => {
      const next = [clean, ...prev.filter((x) => x !== clean)].slice(0, 6);
      try {
        localStorage.setItem(HISTORY_KEY, JSON.stringify(next));
      } catch {
        /* ignore */
      }
      return next;
    });
  };

  const runSearch = async (overrideQ?: string, overrideSource?: DiscoverSource) => {
    const q = (overrideQ ?? query).trim();
    const src = overrideSource ?? source;
    if (!q) return;
    if (overrideQ !== undefined) setQuery(overrideQ);
    setSearching(true);
    setHasSearched(true);
    pushHistory(q);
    try {
      const res = await api.discoverPapers(q, src);
      setResults(res.results);
      setSelectedId(res.results[0]?.id || null);
    } catch (e) {
      alert(`搜索失败：${e instanceof Error ? e.message : '网络错误'}`);
    } finally {
      setSearching(false);
    }
  };

  useEffect(() => {
    if (initialQuery && initialQuery.trim()) {
      const q = initialQuery.trim();
      onConsumeInitialQuery?.();
      void runSearch(q);
    }
  }, [initialQuery]);

  const handleSelectSource = (nextSource: DiscoverSource) => {
    setSource(nextSource);
    if (query.trim()) {
      void runSearch(query, nextSource);
    }
  };

  const displayedResults = useMemo(() => {
    let list = onlyOpenPdf ? results.filter((r) => Boolean(r.pdf_url)) : [...results];
    if (sortMode === 'year') {
      list.sort((a, b) => (b.year || 0) - (a.year || 0));
    } else if (sortMode === 'citations') {
      list.sort((a, b) => (b.citation_count || 0) - (a.citation_count || 0));
    }
    return list;
  }, [onlyOpenPdf, results, sortMode]);

  const detailPaper = useMemo(
    () => displayedResults.find((r) => r.id === selectedId) || displayedResults[0] || null,
    [displayedResults, selectedId]
  );

  const handleImport = async (item: DiscoverPaper, e?: React.MouseEvent) => {
    e?.stopPropagation();
    if (!item.pdf_url) return;
    setImportingId(item.id);
    try {
      const res = await api.importFromUrl({
        url: item.pdf_url,
        title: item.title,
        authors: item.authors,
        year: item.year,
        venue: item.venue,
        arxiv_id: item.arxiv_id,
        doi: item.doi,
        abstract: item.abstract,
        source: item.source,
        folder_id: targetFolderId || null,
      });
      onPaperImported(res.paper.id);
    } catch (err) {
      alert(`下载导入失败：${err instanceof Error ? err.message : '未知错误'}`);
    } finally {
      setImportingId(null);
    }
  };

  const openCnkiQuick = () => {
    const q = query.trim() || '深度学习';
    nativeOpenExternal(`https://kns.cnki.net/kns8s/defaultresult/index?kw=${encodeURIComponent(q)}`);
  };

  const openScholarQuick = () => {
    const q = query.trim() || 'Attention Is All You Need';
    nativeOpenExternal(`https://scholar.google.com/scholar?q=${encodeURIComponent(q)}`);
  };

  return (
    <main style={{ flex: 1, background: 'transparent', display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden' }}>
      {/* 顶部双层液态玻璃检索控制台 */}
      <div
        className="glass-sidebar"
        style={{
          padding: '16px 24px 12px',
          borderBottom: '1px solid var(--border-subtle)',
          flexShrink: 0,
        }}
      >
        <div style={{ maxWidth: 1180, margin: '0 auto' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, marginBottom: 12 }}>
            <div>
              <h1 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>找论文</h1>
              <div style={{ fontSize: 12, color: 'var(--text-muted)', marginTop: 2 }}>
                直连谷歌学术、中国知网中文库、arXiv、Semantic Scholar 与 PubMed · 左侧选篇、右侧实时检视完整详情与原文入口
              </div>
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              {folders.length > 0 && (
                <div className="liquid-pill" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, height: 30, padding: '0 10px', borderRadius: 8, fontSize: 12 }}>
                  <FolderOpen size={12} color="var(--text-muted)" />
                  <select
                    value={targetFolderId}
                    onChange={(e) => setTargetFolderId(e.target.value)}
                    title="一键导入目标文件夹"
                    style={{ background: 'transparent', border: 'none', outline: 'none', fontSize: 12, cursor: 'pointer' }}
                  >
                    <option value="">入库至：未分类</option>
                    {folders.map((f) => (
                      <option key={f.id} value={f.id}>
                        入库至：{f.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <button type="button" onClick={openCnkiQuick} style={extChipBtn} className="liquid-pill">
                <Globe size={12} color="var(--accent-teal)" />
                <span>知网官网</span>
                <ExternalLink size={11} />
              </button>
              <button type="button" onClick={openScholarQuick} style={extChipBtn} className="liquid-pill">
                <Globe size={12} color="#60a5fa" />
                <span>谷歌学术官网</span>
                <ExternalLink size={11} />
              </button>
            </div>
          </div>

          {/* 主搜索输入框 */}
          <div style={{ display: 'flex', gap: 9, marginBottom: 10 }}>
            <div
              className="liquid-glass"
              style={{
                flex: 1,
                height: 40,
                display: 'flex',
                alignItems: 'center',
                gap: 9,
                padding: '0 14px',
                borderRadius: 11,
              }}
            >
              <Search size={15} color="var(--text-muted)" />
              <input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void runSearch();
                }}
                placeholder="输入论文标题、中英文关键词、作者、DOI 或 arXiv ID（回车立即检索）..."
                style={{ flex: 1, background: 'transparent', border: 'none', outline: 'none', fontSize: 13.5 }}
              />
              {query && (
                <button
                  type="button"
                  className="tb-btn"
                  onClick={() => setQuery('')}
                  title="清空"
                >
                  <X size={13} />
                </button>
              )}
            </div>

            <button
              type="button"
              disabled={searching || !query.trim()}
              onClick={() => void runSearch()}
              style={{
                height: 40,
                padding: '0 22px',
                borderRadius: 11,
                border: 'none',
                background: 'var(--accent-blue)',
                color: '#fff',
                fontWeight: 500,
                fontSize: 13.5,
                cursor: query.trim() ? 'pointer' : 'default',
                opacity: query.trim() ? 1 : 0.6,
              }}
            >
              {searching ? '检索中...' : '搜索'}
            </button>
          </div>

          {/* 第二层：可视化数据源分段胶囊 + 排序与 PDF 直导筛选 */}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
            <div className="mode-switch-group" style={{ padding: 3, borderRadius: 10, overflowX: 'auto' }}>
              {SOURCES.map((src) => {
                const active = source === src.id;
                return (
                  <button
                    key={src.id}
                    type="button"
                    onClick={() => handleSelectSource(src.id)}
                    style={{
                      position: 'relative',
                      height: 26,
                      padding: '0 11px',
                      borderRadius: 7,
                      border: 'none',
                      background: 'transparent',
                      color: active ? '#fff' : 'var(--text-secondary)',
                      fontSize: 12,
                      fontWeight: active ? 500 : 400,
                      cursor: 'pointer',
                      zIndex: 1,
                      whiteSpace: 'nowrap',
                    }}
                  >
                    {active && (
                      <motion.span
                        layoutId="discover-source-pill"
                        className="mode-active-pill"
                        transition={{ type: 'spring', stiffness: 460, damping: 34, mass: 0.7 }}
                      />
                    )}
                    {src.label}
                  </button>
                );
              })}
            </div>

            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <button
                type="button"
                onClick={() => setOnlyOpenPdf((v) => !v)}
                className="liquid-pill"
                style={{
                  height: 28,
                  padding: '0 10px',
                  borderRadius: 8,
                  display: 'inline-flex',
                  alignItems: 'center',
                  gap: 5,
                  fontSize: 11.5,
                  cursor: 'pointer',
                  background: onlyOpenPdf ? 'var(--accent-teal-bg)' : undefined,
                  borderColor: onlyOpenPdf ? 'rgba(45, 212, 191, 0.4)' : undefined,
                  color: onlyOpenPdf ? 'var(--accent-teal)' : 'var(--text-secondary)',
                }}
              >
                <FileCheck2 size={12} />
                <span>仅看可导入 PDF</span>
              </button>

              <select
                value={sortMode}
                onChange={(e) => setSortMode(e.target.value as SortMode)}
                className="liquid-pill"
                style={{ height: 28, padding: '0 9px', borderRadius: 8, fontSize: 11.5, outline: 'none', cursor: 'pointer' }}
              >
                <option value="relevance">按相关度排序</option>
                <option value="year">按最新年份</option>
                <option value="citations">按最高引用</option>
              </select>
            </div>
          </div>
        </div>
      </div>

      {/* 主工作区：未搜前清爽初始引导，搜后左右分栏联动检视 */}
      <div style={{ flex: 1, minHeight: 0, overflow: 'hidden', display: 'flex', justifyContent: 'center', padding: '16px 24px 20px' }}>
        <div style={{ width: '100%', maxWidth: 1180, display: 'flex', gap: 16, minHeight: 0 }}>
          {!hasSearched ? (
            <div style={{ flex: 1, overflowY: 'auto', paddingTop: 12 }}>
              {history.length > 0 && (
                <div style={{ marginBottom: 22 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 12, color: 'var(--text-muted)', marginBottom: 9 }}>
                    <Clock size={12} />
                    <span>最近检索记录</span>
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {history.map((h) => (
                      <button
                        key={h}
                        type="button"
                        onClick={() => void runSearch(h)}
                        className="liquid-pill"
                        style={{
                          padding: '5px 12px',
                          borderRadius: 999,
                          fontSize: 12,
                          color: 'var(--text-secondary)',
                          cursor: 'pointer',
                        }}
                      >
                        {h}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 14 }}>
                <div className="liquid-glass" style={{ borderRadius: 14, padding: 18 }}>
                  <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>中英文全库聚合</div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.55 }}>
                    直接检索谷歌学术索引、中国知网中文学术、arXiv、Semantic Scholar 与 PubMed，点选上方数据源胶囊即时切换来源。
                  </div>
                </div>
                <div className="liquid-glass" style={{ borderRadius: 14, padding: 18 }}>
                  <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>左列表 · 右详情面板</div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.55 }}>
                    点击任意文献卡片，右侧立即展开完整摘要、全部作者机构、DOI、BibTeX 引用及网页直达链接，不再弹出遮挡弹窗。
                  </div>
                </div>
                <div className="liquid-glass" style={{ borderRadius: 14, padding: 18 }}>
                  <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 6 }}>一键入库双语精读</div>
                  <div style={{ fontSize: 12.5, color: 'var(--text-secondary)', lineHeight: 1.55 }}>
                    开放获取论文可直接在列表或右侧详情栏一键下载并导入所选文件夹，自动解析双语段落与公式坐标。
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <>
              {/* 左侧结果卡片流 */}
              <div style={{ flex: 1.15, overflowY: 'auto', paddingRight: 4, display: 'flex', flexDirection: 'column', gap: 10 }}>
                {searching && (
                  <div className="liquid-glass" style={{ padding: 28, borderRadius: 12, textAlign: 'center', color: 'var(--text-muted)' }}>
                    正在跨学术索引检索「{query}」...
                  </div>
                )}

                {!searching && displayedResults.length === 0 && (
                  <div className="liquid-glass" style={{ padding: 36, borderRadius: 12, textAlign: 'center', color: 'var(--text-muted)' }}>
                    未找到匹配文献，可尝试更换中英文关键词、关闭「仅看可导入 PDF」或切换上方来源胶囊。
                  </div>
                )}

                {!searching &&
                  displayedResults.map((item) => {
                    const isActive = detailPaper?.id === item.id;
                    return (
                      <div
                        key={item.id}
                        onClick={() => setSelectedId(item.id)}
                        className="liquid-glass"
                        style={{
                          borderRadius: 12,
                          padding: '13px 15px',
                          cursor: 'pointer',
                          borderColor: isActive ? 'var(--accent-blue)' : undefined,
                          boxShadow: isActive ? '0 0 0 1px rgba(59,130,246,0.45), var(--glass-rim)' : undefined,
                          transition: 'border-color 0.14s, transform 0.14s',
                        }}
                      >
                        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'flex-start' }}>
                          <div style={{ flex: 1, minWidth: 0 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 7, flexWrap: 'wrap', marginBottom: 5 }}>
                              <span
                                style={{
                                  fontSize: 10.5,
                                  padding: '1px 7px',
                                  borderRadius: 999,
                                  background:
                                    item.source === 'CNKI'
                                      ? 'var(--accent-teal-bg)'
                                      : item.source === 'SCHOLAR'
                                      ? 'rgba(59, 130, 246, 0.2)'
                                      : 'rgba(168, 85, 247, 0.2)',
                                  color:
                                    item.source === 'CNKI'
                                      ? 'var(--accent-teal)'
                                      : item.source === 'SCHOLAR'
                                      ? '#60a5fa'
                                      : '#c084fc',
                                  fontWeight: 600,
                                }}
                              >
                                {item.source_label || item.source}
                              </span>
                              {item.year && <span style={{ fontSize: 11.5, color: 'var(--text-muted)' }}>{item.year}</span>}
                              {item.venue && (
                                <span
                                  style={{
                                    fontSize: 11.5,
                                    color: 'var(--text-muted)',
                                    maxWidth: 220,
                                    overflow: 'hidden',
                                    textOverflow: 'ellipsis',
                                    whiteSpace: 'nowrap',
                                  }}
                                >
                                  · {item.venue}
                                </span>
                              )}
                              {item.citation_count !== null && (
                                <span style={{ fontSize: 11, color: 'var(--accent-teal)' }}>被引 {item.citation_count}</span>
                              )}
                            </div>

                            <div style={{ fontWeight: 600, fontSize: 14, lineHeight: 1.38, marginBottom: 4 }}>{item.title}</div>
                            <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 5 }}>
                              {item.authors.slice(0, 4).join(', ')}
                              {item.authors.length > 4 ? ` 等 ${item.authors.length} 人` : ''}
                            </div>
                            {item.abstract && (
                              <div
                                style={{
                                  fontSize: 12,
                                  color: 'var(--text-muted)',
                                  lineHeight: 1.48,
                                  display: '-webkit-box',
                                  WebkitLineClamp: 2,
                                  WebkitBoxOrient: 'vertical',
                                  overflow: 'hidden',
                                }}
                              >
                                {item.abstract}
                              </div>
                            )}
                          </div>

                          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 6, flexShrink: 0 }}>
                            {item.pdf_url ? (
                              <button
                                type="button"
                                disabled={importingId === item.id}
                                onClick={(e) => void handleImport(item, e)}
                                style={{
                                  height: 29,
                                  padding: '0 11px',
                                  borderRadius: 8,
                                  border: 'none',
                                  background: 'var(--accent-blue)',
                                  color: '#fff',
                                  fontSize: 11.5,
                                  fontWeight: 500,
                                  cursor: 'pointer',
                                  display: 'inline-flex',
                                  alignItems: 'center',
                                  gap: 4,
                                }}
                              >
                                <Download size={12} />
                                <span>{importingId === item.id ? '导入中' : '导入'}</span>
                              </button>
                            ) : (
                              <span style={{ fontSize: 11, color: 'var(--text-muted)', padding: '3px 7px' }}>仅网页</span>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
              </div>

              {/* 右侧固定详情检视面板（无遮挡） */}
              {detailPaper && (
                <div
                  className="liquid-glass-heavy"
                  style={{
                    flex: 0.95,
                    borderRadius: 14,
                    padding: '18px 20px',
                    display: 'flex',
                    flexDirection: 'column',
                    minHeight: 0,
                    overflow: 'hidden',
                  }}
                >
                  <div style={{ flex: 1, overflowY: 'auto', paddingRight: 4 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', marginBottom: 10 }}>
                      <span
                        style={{
                          fontSize: 11,
                          padding: '2px 8px',
                          borderRadius: 999,
                          background: 'var(--accent-teal-bg)',
                          color: 'var(--accent-teal)',
                          fontWeight: 600,
                        }}
                      >
                        {detailPaper.source_label || detailPaper.source}
                      </span>
                      {(detailPaper.publication_date || detailPaper.year) && (
                        <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>
                          {detailPaper.publication_date || detailPaper.year}
                        </span>
                      )}
                      {detailPaper.citation_count !== null && (
                        <span style={{ fontSize: 12, color: 'var(--accent-teal)' }}>
                          被引 {detailPaper.citation_count} 次
                        </span>
                      )}
                      {detailPaper.is_open_access && (
                        <span
                          style={{
                            fontSize: 11,
                            padding: '1px 7px',
                            borderRadius: 5,
                            background: 'rgba(52,211,153,0.16)',
                            color: '#34d399',
                          }}
                        >
                          Open Access
                        </span>
                      )}
                    </div>

                    <h2 style={{ margin: '0 0 10px', fontSize: 16.5, lineHeight: 1.4 }}>{detailPaper.title}</h2>

                    <div style={{ marginBottom: 12 }}>
                      <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginBottom: 5 }}>作者与所属机构</div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                        {(detailPaper.authors_detail && detailPaper.authors_detail.length > 0
                          ? detailPaper.authors_detail
                          : detailPaper.authors.map((a) => ({ name: a, affiliation: '' }))
                        ).map((ad, i) => (
                          <div key={i} className="liquid-pill" style={{ fontSize: 11.5, padding: '3px 9px', borderRadius: 7 }}>
                            <span style={{ fontWeight: 500 }}>{ad.name}</span>
                            {ad.affiliation && <span style={{ color: 'var(--text-muted)' }}> · {ad.affiliation}</span>}
                          </div>
                        ))}
                      </div>
                    </div>

                    <div
                      className="liquid-pill"
                      style={{
                        borderRadius: 10,
                        padding: '10px 12px',
                        marginBottom: 12,
                        display: 'grid',
                        gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))',
                        gap: 6,
                        fontSize: 12,
                      }}
                    >
                      {detailPaper.venue && (
                        <div>
                          <span style={{ color: 'var(--text-muted)' }}>期刊/会议：</span>
                          <span>
                            {detailPaper.venue} {detailPaper.volume_issue || ''}
                          </span>
                        </div>
                      )}
                      {detailPaper.doi && (
                        <div>
                          <span style={{ color: 'var(--text-muted)' }}>DOI：</span>
                          <span style={{ wordBreak: 'break-all' }}>{detailPaper.doi}</span>
                        </div>
                      )}
                      {detailPaper.arxiv_id && (
                        <div>
                          <span style={{ color: 'var(--text-muted)' }}>arXiv：</span>
                          <span>{detailPaper.arxiv_id}</span>
                        </div>
                      )}
                    </div>

                    {detailPaper.concepts && detailPaper.concepts.length > 0 && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 12 }}>
                        {detailPaper.concepts.map((c) => (
                          <span
                            key={c}
                            style={{
                              fontSize: 11,
                              padding: '2px 8px',
                              borderRadius: 999,
                              background: 'rgba(59,130,246,0.14)',
                              color: '#60a5fa',
                            }}
                          >
                            {c}
                          </span>
                        ))}
                      </div>
                    )}

                    <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 6 }}>完整摘要</div>
                    <div
                      className="liquid-pill"
                      style={{
                        fontSize: 13,
                        lineHeight: 1.66,
                        color: 'var(--text-primary)',
                        padding: '12px 14px',
                        borderRadius: 10,
                        marginBottom: 14,
                        whiteSpace: 'pre-wrap',
                      }}
                    >
                      {detailPaper.abstract || '该数据源暂未返回完整摘要文本，可点击下方链接跳转原网页或知网查看全文。'}
                    </div>
                  </div>

                  {/* 底部固定操作组 */}
                  <div
                    style={{
                      display: 'flex',
                      flexWrap: 'wrap',
                      alignItems: 'center',
                      justifyContent: 'space-between',
                      gap: 8,
                      paddingTop: 12,
                      borderTop: '1px solid var(--border-subtle)',
                    }}
                  >
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                      {detailPaper.web_url && (
                        <button type="button" onClick={() => nativeOpenExternal(detailPaper.web_url!)} style={extChipBtn} className="liquid-pill">
                          <ExternalLink size={12} />
                          <span>打开原网页</span>
                        </button>
                      )}
                      {detailPaper.cnki_url && (
                        <button type="button" onClick={() => nativeOpenExternal(detailPaper.cnki_url!)} style={extChipBtn} className="liquid-pill">
                          <Globe size={12} color="var(--accent-teal)" />
                          <span>知网</span>
                        </button>
                      )}
                      {detailPaper.scholar_url && (
                        <button type="button" onClick={() => nativeOpenExternal(detailPaper.scholar_url!)} style={extChipBtn} className="liquid-pill">
                          <Globe size={12} color="#60a5fa" />
                          <span>谷歌学术</span>
                        </button>
                      )}
                      {detailPaper.bibtex && (
                        <button
                          type="button"
                          onClick={() => {
                            void navigator.clipboard.writeText(detailPaper.bibtex!);
                            setCopiedBib(true);
                            window.setTimeout(() => setCopiedBib(false), 1400);
                          }}
                          style={extChipBtn}
                          className="liquid-pill"
                        >
                          {copiedBib ? <Check size={12} color="var(--accent-teal)" /> : <Copy size={12} />}
                          <span>{copiedBib ? '已复制' : 'BibTeX'}</span>
                        </button>
                      )}
                    </div>

                    {detailPaper.pdf_url && (
                      <button
                        type="button"
                        disabled={importingId === detailPaper.id}
                        onClick={() => void handleImport(detailPaper)}
                        style={{
                          height: 33,
                          padding: '0 15px',
                          borderRadius: 9,
                          border: 'none',
                          background: 'var(--accent-blue)',
                          color: '#fff',
                          fontWeight: 500,
                          fontSize: 12.5,
                          cursor: 'pointer',
                          display: 'inline-flex',
                          alignItems: 'center',
                          gap: 6,
                        }}
                      >
                        <FileText size={14} />
                        <span>{importingId === detailPaper.id ? '正在导入...' : '导入并开始精读'}</span>
                      </button>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </main>
  );
};

const extChipBtn: React.CSSProperties = {
  height: 30,
  padding: '0 10px',
  borderRadius: 8,
  fontSize: 11.5,
  cursor: 'pointer',
  display: 'inline-flex',
  alignItems: 'center',
  gap: 5,
};
