import React, { useEffect, useMemo, useState } from 'react';
import { createPortal } from 'react-dom';
import { motion } from 'framer-motion';
import {
  Award,
  BookCheck,
  Clock,
  Flame,
  FolderKanban,
  Highlighter,
  MessageSquare,
  Network,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Search,
} from 'lucide-react';
import type { CareerStatsResponse } from '../../types';
import { api } from '../../api/client';
import { KnowledgeGraph3D } from './KnowledgeGraph3D';

interface CareerViewProps {
  appearance?: 'light' | 'dark';
  onOpenPaper: (paperId: string) => void;
  onFilterLibraryByKeyword: (kw: string) => void;
  onSearchDiscover: (kw: string) => void;
}

function formatDuration(totalSec: number): string {
  if (!totalSec || totalSec < 60) return `${Math.max(0, totalSec)} 秒`;
  const mins = Math.round(totalSec / 60);
  if (mins < 60) return `${mins} 分钟`;
  const hrs = Math.floor(mins / 60);
  const rem = mins % 60;
  return rem > 0 ? `${hrs} 小时 ${rem} 分钟` : `${hrs} 小时`;
}

const HEAT_COLORS = [
  'rgba(148, 163, 184, 0.14)',
  'rgba(45, 212, 191, 0.30)',
  'rgba(45, 212, 191, 0.56)',
  'rgba(20, 184, 166, 0.80)',
  '#2dd4bf',
];

const GRAPH_PALETTE = ['#60a5fa', '#2dd4bf', '#a78bfa', '#38bdf8', '#f472b6', '#34d399'];

export const CareerView: React.FC<CareerViewProps> = ({
  appearance = 'dark',
  onOpenPaper,
  onFilterLibraryByKeyword,
  onSearchDiscover,
}) => {
  const [data, setData] = useState<CareerStatsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [rangeDays, setRangeDays] = useState<365 | 180>(365);
  const [hoveredCell, setHoveredCell] = useState<{
    date: string;
    minutes: number;
    duration_sec: number;
    papers: Array<{ id: string; title: string }>;
    x: number;
    y: number;
  } | null>(null);
  const [hoveredDayIdx, setHoveredDayIdx] = useState<number | null>(null);
  const [selectedKw, setSelectedKw] = useState<{
    text: string;
    count: number;
    paper_count: number;
  } | null>(null);
  const [graphResetNonce, setGraphResetNonce] = useState(0);
  const [graphAutoRotate, setGraphAutoRotate] = useState(true);

  const loadStats = async () => {
    setLoading(true);
    try {
      const res = await api.getCareerStats();
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadStats();
  }, []);

  const heatmapWeeks = useMemo(() => {
    if (!data) return [];
    const slice = rangeDays === 180 ? data.heatmap.slice(-182) : data.heatmap;
    const weeks: Array<typeof slice> = [];
    for (let i = 0; i < slice.length; i += 7) {
      weeks.push(slice.slice(i, i + 7));
    }
    return weeks;
  }, [data, rangeDays]);

  const graphNodes = data?.keyword_graph?.nodes || [];
  const graphEdges = data?.keyword_graph?.edges || [];

  if (loading || !data) {
    return (
      <main style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)' }}>
        正在汇总学术阅读生涯统计...
      </main>
    );
  }

  const { overview, recent_14d, folder_stats, top_papers } = data;
  const r14 = data.rhythm_14d_summary || {
    total_minutes: Math.round(recent_14d.reduce((s, d) => s + d.minutes, 0) * 10) / 10,
    active_days: recent_14d.filter((d) => d.duration_sec > 0).length,
    active_avg_minutes: 0,
    peak_day: '--',
    peak_minutes: 0,
    daily_goal_minutes: 30,
    today_minutes: recent_14d[recent_14d.length - 1]?.minutes || 0,
  };

  const completionPct =
    overview.total_papers > 0 ? Math.round((overview.completed_papers / overview.total_papers) * 100) : 0;

  // 近 14 日柱线复合图坐标
  const max14Min = Math.max(r14.daily_goal_minutes, ...recent_14d.map((d) => d.minutes), 20);
  const chartW = 540;
  const chartH = 190;
  const plotLeft = 24;
  const plotRight = chartW - 18;
  const plotTop = 20;
  const plotBottom = chartH - 26;
  const plotH = plotBottom - plotTop;
  const barStep = (plotRight - plotLeft) / Math.max(1, recent_14d.length);

  const pts = recent_14d.map((d, idx) => {
    const x = plotLeft + idx * barStep + barStep * 0.5;
    const hVal = (d.minutes / max14Min) * plotH;
    const y = plotBottom - hVal;
    return { x, y, barH: Math.max(d.minutes > 0 ? 4 : 1.5, hVal), ...d };
  });
  const goalY = plotBottom - (r14.daily_goal_minutes / max14Min) * plotH;
  const linePath = pts.map((p, i) => `${i === 0 ? 'M' : 'L'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const goalProgressPct = Math.min(100, Math.round((r14.today_minutes / Math.max(1, r14.daily_goal_minutes)) * 100));

  return (
    <main style={{ flex: 1, overflowY: 'auto', padding: '24px 30px 44px' }}>
      <div style={{ maxWidth: 1160, margin: '0 auto', display: 'flex', flexDirection: 'column', gap: 18 }}>
        {/* 标题与刷新 */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10 }}>
          <div>
            <h1 style={{ margin: 0, fontSize: 21, fontWeight: 600 }}>学术阅读生涯</h1>
            <div style={{ fontSize: 12.5, color: 'var(--text-muted)', marginTop: 3 }}>
              记录专注精读时长、研究主题思维关系图谱与持久科研沉淀（删除高亮或对话后总次数保持保留）
            </div>
          </div>
          <button
            type="button"
            onClick={() => void loadStats()}
            className="liquid-pill"
            style={{
              height: 32,
              padding: '0 12px',
              borderRadius: 9,
              display: 'inline-flex',
              alignItems: 'center',
              gap: 6,
              fontSize: 12,
              cursor: 'pointer',
            }}
          >
            <RefreshCw size={13} />
            <span>刷新统计</span>
          </button>
        </div>

        {/* 1. 核心指标矩阵（4 卡） */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: 14 }}>
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25 }}
            className="liquid-glass"
            style={{ borderRadius: 15, padding: '16px 18px', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}
          >
            <div>
              <div style={metricLabelStyle}>
                <BookCheck size={13} color="var(--accent-teal)" />
                <span>完整已读论文</span>
              </div>
              <div style={{ fontSize: 28, fontWeight: 700, marginTop: 6 }}>
                {overview.completed_papers}
                <span style={{ fontSize: 13, fontWeight: 400, color: 'var(--text-muted)', marginLeft: 5 }}>
                  / {overview.total_papers} 篇
                </span>
              </div>
              <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 4 }}>
                当前在读 {overview.reading_papers} 篇 · 完读率 {completionPct}%
              </div>
            </div>
            <svg width="56" height="56" viewBox="0 0 56 56">
              <circle cx="28" cy="28" r="22" fill="none" stroke="rgba(148,163,184,0.18)" strokeWidth="5" />
              <circle
                cx="28"
                cy="28"
                r="22"
                fill="none"
                stroke="#2dd4bf"
                strokeWidth="5"
                strokeLinecap="round"
                strokeDasharray={`${(2 * Math.PI * 22 * completionPct) / 100} ${2 * Math.PI * 22}`}
                transform="rotate(-90 28 28)"
              />
              <text x="28" y="32" textAnchor="middle" fill="var(--text-primary)" fontSize="11.5" fontWeight="600">
                {completionPct}%
              </text>
            </svg>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, delay: 0.05 }}
            className="liquid-glass"
            style={{ borderRadius: 15, padding: '16px 18px' }}
          >
            <div style={metricLabelStyle}>
              <Clock size={13} color="#60a5fa" />
              <span>累计专注阅读时长</span>
            </div>
            <div style={{ fontSize: 25, fontWeight: 700, marginTop: 6 }}>{formatDuration(overview.total_duration_sec)}</div>
            <div style={{ fontSize: 11.5, color: 'var(--accent-teal)', marginTop: 5 }}>
              今日已专注：{formatDuration(overview.today_duration_sec)}
            </div>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, delay: 0.1 }}
            className="liquid-glass"
            style={{ borderRadius: 15, padding: '16px 18px' }}
          >
            <div style={metricLabelStyle}>
              <Flame size={13} color="#f59e0b" />
              <span>连续阅读天数</span>
            </div>
            <div style={{ fontSize: 28, fontWeight: 700, marginTop: 6 }}>
              {overview.current_streak_days}
              <span style={{ fontSize: 13, fontWeight: 400, color: 'var(--text-muted)', marginLeft: 5 }}>天</span>
            </div>
            <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 4 }}>
              历史最长连续：{overview.longest_streak_days} 天
            </div>
          </motion.div>

          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.25, delay: 0.15 }}
            className="liquid-glass"
            style={{ borderRadius: 15, padding: '16px 18px' }}
          >
            <div style={metricLabelStyle}>
              <Award size={13} color="#a78bfa" />
              <span>累计精读沉淀总计</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'baseline', gap: 14, marginTop: 8 }}>
              <div>
                <div style={{ fontSize: 22, fontWeight: 700 }}>{overview.total_pages_read}</div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>已读页数</div>
              </div>
              <div>
                <div style={{ fontSize: 22, fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                  {overview.total_highlights}
                  <Highlighter size={13} color="#f59e0b" />
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>累计高亮</div>
              </div>
              <div>
                <div style={{ fontSize: 22, fontWeight: 700, display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                  {overview.total_ai_questions}
                  <MessageSquare size={13} color="#60a5fa" />
                </div>
                <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>累计提问</div>
              </div>
            </div>
          </motion.div>
        </div>

        {/* 2. 阅读时长日期热力图 */}
        <section className="liquid-glass" style={{ borderRadius: 16, padding: '18px 20px', position: 'relative' }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 10, marginBottom: 14 }}>
            <div>
              <div style={{ fontSize: 14.5, fontWeight: 600 }}>阅读时长日期热力图</div>
              <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>
                色阶深度对应每日真实专注阅读分钟数（悬停格子可查看具体日期、时长与当日阅读论文）
              </div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 14 }}>
              <div className="mode-switch-group" style={{ padding: 2 }}>
                <button
                  type="button"
                  onClick={() => setRangeDays(180)}
                  style={{
                    height: 24,
                    padding: '0 9px',
                    borderRadius: 6,
                    border: 'none',
                    background: rangeDays === 180 ? 'var(--accent-blue)' : 'transparent',
                    color: rangeDays === 180 ? '#fff' : 'var(--text-secondary)',
                    fontSize: 11.5,
                    cursor: 'pointer',
                  }}
                >
                  近半年
                </button>
                <button
                  type="button"
                  onClick={() => setRangeDays(365)}
                  style={{
                    height: 24,
                    padding: '0 9px',
                    borderRadius: 6,
                    border: 'none',
                    background: rangeDays === 365 ? 'var(--accent-blue)' : 'transparent',
                    color: rangeDays === 365 ? '#fff' : 'var(--text-secondary)',
                    fontSize: 11.5,
                    cursor: 'pointer',
                  }}
                >
                  近一年
                </button>
              </div>

              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4, fontSize: 11, color: 'var(--text-muted)' }}>
                <span>少</span>
                {HEAT_COLORS.map((hex, i) => (
                  <span key={i} style={{ width: 11, height: 11, borderRadius: 3, background: hex, display: 'inline-block' }} />
                ))}
                <span>90m+</span>
              </div>
            </div>
          </div>

          <div style={{ overflowX: 'auto', paddingBottom: 4 }}>
            <div style={{ display: 'inline-flex', gap: 4, alignItems: 'flex-start' }}>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 4, marginRight: 6, fontSize: 10, color: 'var(--text-muted)' }}>
                {['一', '', '三', '', '五', '', '日'].map((lbl, idx) => (
                  <div key={idx} style={{ height: 12, lineHeight: '12px' }}>
                    {lbl}
                  </div>
                ))}
              </div>
              {heatmapWeeks.map((week, wIdx) => (
                <div key={wIdx} style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                  {week.map((cell) => (
                    <div
                      key={cell.date}
                      onMouseEnter={(e) => {
                        const rect = (e.currentTarget as HTMLElement).getBoundingClientRect();
                        setHoveredCell({
                          date: cell.date,
                          minutes: cell.minutes,
                          duration_sec: cell.duration_sec,
                          papers: cell.papers,
                          x: rect.left + rect.width * 0.5,
                          y: rect.top,
                        });
                      }}
                      onMouseLeave={() => setHoveredCell(null)}
                      style={{
                        width: 12,
                        height: 12,
                        borderRadius: 3,
                        background: HEAT_COLORS[cell.level] || HEAT_COLORS[0],
                        boxShadow: cell.level >= 3 ? '0 0 8px rgba(45, 212, 191, 0.35)' : undefined,
                        cursor: 'pointer',
                      }}
                    />
                  ))}
                </div>
              ))}
            </div>
          </div>

          {hoveredCell &&
            createPortal(
              <div
                data-testid="heatmap-tooltip"
                className="liquid-glass-heavy"
                style={{
                  position: 'fixed',
                  left: Math.max(115, Math.min(window.innerWidth - 115, hoveredCell.x)),
                  top: Math.max(16, hoveredCell.y - 10),
                  transform: 'translate(-50%, -100%)',
                  zIndex: 9999,
                  padding: '7px 11px',
                  borderRadius: 10,
                  pointerEvents: 'none',
                  fontSize: 11.5,
                  minWidth: 180,
                  maxWidth: 320,
                  boxShadow: '0 14px 34px rgba(0, 0, 0, 0.48)',
                }}
              >
                <div style={{ fontWeight: 600 }}>
                  {hoveredCell.date} · {hoveredCell.duration_sec > 0 ? formatDuration(hoveredCell.duration_sec) : '当日未阅读'}
                </div>
                {hoveredCell.papers.length > 0 && (
                  <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 3 }}>
                    精读：{hoveredCell.papers.map((p) => p.title).join('、')}
                  </div>
                )}
              </div>,
              document.body
            )}
        </section>

        {/* 3. 双栏：思维脑图关系词云 + 充实版「近 14 日精读节奏」 */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(430px, 1fr))', gap: 16 }}>
          {/* 3D 物理力导向知识图谱（3d-force-graph + Three.js） */}
          <section className="liquid-glass" style={{ borderRadius: 16, padding: '18px 20px', display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 14.5, fontWeight: 600 }}>
                <Network size={15} color="var(--accent-teal)" />
                <span>研究主题 3D 知识图谱</span>
              </div>
              <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                <span style={{ fontSize: 11, color: 'var(--text-muted)', marginRight: 2 }}>旋转/缩放/单点拖拽 · 点击聚焦</span>
                <button
                  type="button"
                  data-testid="graph-autorotate-btn"
                  className="tb-btn"
                  title={graphAutoRotate ? '暂停空间漫游' : '开启空间漫游'}
                  onClick={() => setGraphAutoRotate((v) => !v)}
                  style={{ height: 24, padding: '0 7px', border: '1px solid var(--border-subtle)', fontSize: 11 }}
                >
                  {graphAutoRotate ? <Pause size={10.5} /> : <Play size={10.5} />}
                  <span>{graphAutoRotate ? '漫游中' : '漫游'}</span>
                </button>
                <button
                  type="button"
                  className="tb-btn"
                  title="复位 3D 视角"
                  onClick={() => setGraphResetNonce((n) => n + 1)}
                  style={{ height: 24, padding: '0 7px', border: '1px solid var(--border-subtle)', fontSize: 11 }}
                >
                  <RotateCcw size={11} />
                  <span>复位</span>
                </button>
              </div>
            </div>

            <div className="liquid-pill" style={{ borderRadius: 12, padding: 4, overflow: 'hidden' }}>
              {graphNodes.length <= 1 ? (
                <div style={{ height: 384, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontSize: 12.5 }}>
                  导入文献或生成术语表后将自动构建 3D 知识图谱
                </div>
              ) : (
                <KnowledgeGraph3D
                  appearance={appearance}
                  nodes={graphNodes}
                  edges={graphEdges}
                  selectedText={selectedKw?.text || null}
                  resetNonce={graphResetNonce}
                  autoRotate={graphAutoRotate}
                  onSelectKeyword={(kw) => setSelectedKw(kw)}
                />
              )}
            </div>

            {selectedKw && (
              <div
                className="liquid-pill"
                style={{
                  borderRadius: 9,
                  padding: '8px 11px',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'space-between',
                  gap: 8,
                  fontSize: 12,
                }}
              >
                <span>
                  节点 <strong>{selectedKw.text}</strong> · 词频权重 {selectedKw.count} · 关联 {selectedKw.paper_count} 篇论文
                </span>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button type="button" onClick={() => onFilterLibraryByKeyword(selectedKw.text)} style={miniActionBtn}>
                    在论文库筛选
                  </button>
                  <button
                    type="button"
                    onClick={() => onSearchDiscover(selectedKw.text)}
                    style={{ ...miniActionBtn, background: 'var(--accent-blue)', color: '#fff', border: 'none' }}
                  >
                    <Search size={11} />
                    <span>找同类文献</span>
                  </button>
                </div>
              </div>
            )}
          </section>

          {/* 充实版「近 14 日精读节奏」卡片 */}
          <section className="liquid-glass" style={{ borderRadius: 16, padding: '18px 20px', display: 'flex', flexDirection: 'column', gap: 12 }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
              <div>
                <div style={{ fontSize: 14.5, fontWeight: 600 }}>近 14 日精读节奏</div>
                <div style={{ fontSize: 11.5, color: 'var(--text-muted)', marginTop: 2 }}>
                  每日专注分钟柱状分布 + 目标基准线（{r14.daily_goal_minutes} 分钟/天）
                </div>
              </div>
              <span style={{ fontSize: 12, color: 'var(--accent-teal)', fontWeight: 600 }}>
                14 日总计 {r14.total_minutes}m
              </span>
            </div>

            {/* 顶部 3 枚紧凑 KPI 胶囊 */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
              <div className="liquid-pill" style={{ borderRadius: 9, padding: '7px 10px' }}>
                <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>活跃精读天数</div>
                <div style={{ fontSize: 16, fontWeight: 700, marginTop: 2 }}>
                  {r14.active_days} <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--text-muted)' }}>/ 14 天</span>
                </div>
              </div>
              <div className="liquid-pill" style={{ borderRadius: 9, padding: '7px 10px' }}>
                <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>活跃日均时长</div>
                <div style={{ fontSize: 16, fontWeight: 700, marginTop: 2 }}>
                  {r14.active_avg_minutes} <span style={{ fontSize: 11, fontWeight: 400, color: 'var(--text-muted)' }}>分钟</span>
                </div>
              </div>
              <div className="liquid-pill" style={{ borderRadius: 9, padding: '7px 10px' }}>
                <div style={{ fontSize: 10.5, color: 'var(--text-muted)' }}>单日最高峰值</div>
                <div style={{ fontSize: 16, fontWeight: 700, marginTop: 2 }}>
                  {r14.peak_minutes}m <span style={{ fontSize: 10.5, fontWeight: 400, color: 'var(--text-muted)' }}>({r14.peak_day})</span>
                </div>
              </div>
            </div>

            {/* 柱线复合 SVG 图表 */}
            <div className="liquid-pill" style={{ borderRadius: 12, padding: '8px 6px 4px', position: 'relative' }}>
              <svg viewBox={`0 0 ${chartW} ${chartH}`} style={{ width: '100%', height: 185, display: 'block' }}>
                <defs>
                  <linearGradient id="barGlassGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#2dd4bf" stopOpacity="0.88" />
                    <stop offset="100%" stopColor="#3b82f6" stopOpacity="0.32" />
                  </linearGradient>
                </defs>

                {/* 每日目标参考虚线 */}
                <line
                  x1={plotLeft}
                  y1={goalY}
                  x2={plotRight}
                  y2={goalY}
                  stroke="rgba(245, 158, 11, 0.52)"
                  strokeDasharray="4 3"
                  strokeWidth="1"
                />
                <text x={plotRight - 2} y={goalY - 4} textAnchor="end" fill="rgba(245, 158, 11, 0.85)" fontSize="9.5">
                  目标 {r14.daily_goal_minutes}m
                </text>

                <line x1={plotLeft} y1={plotBottom} x2={plotRight} y2={plotBottom} stroke="rgba(148,163,184,0.22)" />

                {/* 圆角渐变柱 */}
                {pts.map((p, idx) => (
                  <g
                    key={p.date}
                    onMouseEnter={() => setHoveredDayIdx(idx)}
                    onMouseLeave={() => setHoveredDayIdx(null)}
                    style={{ cursor: 'pointer' }}
                  >
                    <rect
                      x={p.x - 9}
                      y={plotBottom - p.barH}
                      width={18}
                      height={p.barH}
                      rx={4}
                      fill={p.minutes > 0 ? 'url(#barGlassGrad)' : 'rgba(148, 163, 184, 0.16)'}
                      opacity={hoveredDayIdx === idx ? 1 : 0.86}
                    />
                    {(idx % 2 === 0 || idx === pts.length - 1) && (
                      <text x={p.x} y={chartH - 7} textAnchor="middle" fill="var(--text-muted)" fontSize="9.5">
                        {p.label}
                      </text>
                    )}
                    {(p.minutes > 0 || hoveredDayIdx === idx) && (
                      <text x={p.x} y={plotBottom - p.barH - 6} textAnchor="middle" fill="var(--text-secondary)" fontSize="9.5" fontWeight="600">
                        {Math.round(p.minutes)}m
                      </text>
                    )}
                  </g>
                ))}

                {/* 平滑趋势折线 */}
                {linePath && <path d={linePath} fill="none" stroke="#60a5fa" strokeWidth="1.8" strokeOpacity="0.82" />}
              </svg>
            </div>

            {/* 底部今日精读目标进度条 */}
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11.5, marginBottom: 4 }}>
                <span style={{ color: 'var(--text-secondary)' }}>今日精读目标进度（{r14.today_minutes} / {r14.daily_goal_minutes} 分钟）</span>
                <span style={{ color: 'var(--accent-teal)', fontWeight: 600 }}>{goalProgressPct}%</span>
              </div>
              <div style={{ height: 6, borderRadius: 999, background: 'var(--bg-input)', overflow: 'hidden' }}>
                <div
                  style={{
                    width: `${Math.max(3, goalProgressPct)}%`,
                    height: '100%',
                    background: 'linear-gradient(90deg, #3b82f6, #2dd4bf)',
                    borderRadius: 999,
                    transition: 'width 0.3s ease',
                  }}
                />
              </div>
            </div>
          </section>
        </div>

        {/* 4. 底部双栏：领域文件夹进度分布 + 精读时长排行榜 */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(420px, 1fr))', gap: 16 }}>
          <section className="liquid-glass" style={{ borderRadius: 16, padding: '18px 20px' }}>
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 14.5, fontWeight: 600, marginBottom: 12 }}>
              <FolderKanban size={14} color="#60a5fa" />
              <span>学科文件夹精读分布</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
              {folder_stats.length === 0 ? (
                <div style={{ fontSize: 12.5, color: 'var(--text-muted)' }}>暂未建立学科文件夹</div>
              ) : (
                folder_stats.map((fs) => {
                  const pct = fs.total > 0 ? Math.round((fs.completed / fs.total) * 100) : 0;
                  return (
                    <div key={fs.id}>
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5, marginBottom: 4 }}>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                          <span style={{ width: 8, height: 8, borderRadius: '50%', background: fs.color }} />
                          <span>{fs.name}</span>
                        </span>
                        <span style={{ color: 'var(--text-muted)', fontSize: 11.5 }}>
                          已读 {fs.completed}/{fs.total} 篇 · {formatDuration(fs.duration_sec)}
                        </span>
                      </div>
                      <div style={{ height: 6, borderRadius: 999, background: 'var(--bg-input)', overflow: 'hidden' }}>
                        <div style={{ width: `${Math.max(4, pct)}%`, height: '100%', background: fs.color, borderRadius: 999 }} />
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </section>

          <section className="liquid-glass" style={{ borderRadius: 16, padding: '18px 20px' }}>
            <div style={{ fontSize: 14.5, fontWeight: 600, marginBottom: 12 }}>精读文献投入榜</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>
              {top_papers.map((tp, idx) => (
                <button
                  key={tp.id}
                  type="button"
                  onClick={() => onOpenPaper(tp.id)}
                  className="liquid-pill"
                  style={{
                    width: '100%',
                    padding: '8px 11px',
                    borderRadius: 9,
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: 10,
                    cursor: 'pointer',
                    textAlign: 'left',
                  }}
                >
                  <div style={{ minWidth: 0, flex: 1 }}>
                    <div style={{ fontSize: 12.5, fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {idx + 1}. {tp.title}
                    </div>
                    <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 2 }}>
                      {tp.read_status === 'read' ? '✓ 已完读' : `进度 ${Math.round(tp.read_progress)}%`} · {tp.highlight_count} 处高亮
                    </div>
                  </div>
                  <span style={{ fontSize: 12, color: 'var(--accent-teal)', fontWeight: 600, flexShrink: 0 }}>
                    {formatDuration(tp.duration_sec)}
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>
      </div>
    </main>
  );
};

const metricLabelStyle: React.CSSProperties = {
  display: 'inline-flex',
  alignItems: 'center',
  gap: 5,
  fontSize: 12,
  color: 'var(--text-secondary)',
};

const miniActionBtn: React.CSSProperties = {
  height: 24,
  padding: '0 9px',
  borderRadius: 6,
  border: '1px solid var(--border-strong)',
  background: 'var(--bg-surface)',
  color: 'var(--text-primary)',
  fontSize: 11.5,
  cursor: 'pointer',
  display: 'inline-flex',
  alignItems: 'center',
  gap: 4,
};
