"""阅读生涯统计与可视化数据路由：阅读时长心跳、年度日期热力图、连续阅读纪录与论文关键词云图。"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter

from ..db import db_session, get_career_counter, utc_now_iso
from ..models import ReadingHeartbeatRequest

router = APIRouter(prefix="/api/stats", tags=["stats"])

EN_STOPWORDS = {
    "about", "above", "across", "after", "against", "algorithm", "algorithms", "all", "also", "although",
    "among", "an", "and", "another", "any", "approach", "approaches", "are", "around", "as", "at", "based",
    "be", "because", "been", "before", "being", "between", "both", "but", "by", "can", "compare", "compared",
    "comparison", "could", "data", "demonstrate", "demonstrates", "different", "do", "does", "done", "due",
    "during", "each", "effective", "either", "enough", "especially", "et", "al", "evaluate", "evaluated",
    "evaluation", "even", "experiments", "experimental", "existing", "first", "for", "from", "further",
    "furthermore", "given", "has", "have", "having", "here", "high", "higher", "however", "in", "include",
    "including", "into", "is", "it", "its", "large", "larger", "learn", "learned", "learning", "less",
    "many", "may", "method", "methods", "model", "models", "more", "most", "much", "multi", "new", "no",
    "not", "novel", "number", "of", "on", "one", "only", "or", "other", "our", "ours", "out", "over",
    "paper", "papers", "performance", "present", "presented", "previous", "propose", "proposed", "provide",
    "recent", "related", "research", "result", "results", "same", "second", "section", "see", "several",
    "show", "shown", "shows", "similar", "since", "single", "so", "some", "state", "study", "such", "system",
    "systems", "table", "task", "tasks", "than", "that", "the", "their", "them", "then", "there", "these",
    "they", "this", "those", "three", "through", "thus", "time", "to", "towards", "training", "two", "under",
    "until", "upon", "use", "used", "using", "various", "very", "via", "we", "well", "were", "what", "when",
    "where", "which", "while", "who", "will", "with", "within", "without", "work", "works", "would", "you",
    "your", "art", "achieve", "achieves", "better", "best", "problem", "problems", "framework", "architecture",
    "significantly", "highly", "without", "across", "simple", "complex", "natural",
}

ZH_STOPWORDS = {
    "基于", "研究", "方法", "模型", "论文", "一种", "提出", "分析", "实验", "结果", "性能", "问题",
    "系统", "通过", "利用", "实现", "以及", "针对", "表明", "结构", "机制", "数据", "任务", "传统",
    "有效", "提升", "本文", "工作", "部分", "设计", "应用", "广泛", "比较", "相关", "能力", "探讨",
    "检验", "实证", "理论", "影响", "视角", "证据", "关系", "变化", "特征", "情况", "作用", "方面",
    "来自", "关于", "中国", "我国", "公司", "企业", "市场", "股票", "作者", "摘要", "关键词", "结论",
}

EN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{2,}")
ZH_SPLIT_RE = re.compile(
    r"(?:——+|—{2,}|—|：|:|、|，|。|；|？|\?|\(|\)|（|）|与|和|及|对|的|中|在|下|了|着|于|"
    r"基于|来自|面向|关于|通过|利用|研究|分析|探讨|检验|实证|理论|影响|机制|视角|证据|成效|预测力)+"
)


def _extract_zh_terms(text: str) -> list[str]:
    """按中文学术连接词与虚词切分短语，保留 2–7 字高信息量专业术语（如投资者关注、涨跌停交易制度）。"""
    out: list[str] = []
    for raw_block in re.findall(r"[\u4e00-\u9fff——：、，。；？与和及对的中在下着于]+", text or ""):
        for seg in ZH_SPLIT_RE.split(raw_block):
            for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", seg):
                clean = chunk.strip()
                if 2 <= len(clean) <= 7 and clean not in ZH_STOPWORDS:
                    out.append(clean)
                elif len(clean) > 7:
                    # 过长短语提取首尾 4 字专业核心词，防止整句被丢弃
                    for sub in (clean[:4], clean[-4:]):
                        if sub not in ZH_STOPWORDS:
                            out.append(sub)
    return out


@router.post("/heartbeat")
def record_reading_heartbeat(payload: ReadingHeartbeatRequest) -> dict[str, Any]:
    """每 15 秒记录一次活跃阅读会话，用于生涯时长累计与日期热力图渲染。"""
    date_str = datetime.now().strftime("%Y-%m-%d")
    now_iso = utc_now_iso()
    row_id = f"{payload.paper_id}_{date_str}"
    with db_session() as conn:
        exists = conn.execute("SELECT id FROM papers WHERE id = ?", (payload.paper_id,)).fetchone()
        if not exists:
            return {"ok": False, "duration_sec": 0}
        conn.execute(
            """
            INSERT INTO reading_sessions (id, paper_id, date_str, duration_sec, pages_viewed, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(paper_id, date_str) DO UPDATE SET
                duration_sec = reading_sessions.duration_sec + excluded.duration_sec,
                pages_viewed = MAX(reading_sessions.pages_viewed, excluded.pages_viewed),
                updated_at = excluded.updated_at
            """,
            (row_id, payload.paper_id, date_str, payload.delta_sec, payload.current_page, now_iso),
        )
        day_total = conn.execute(
            "SELECT COALESCE(SUM(duration_sec), 0) FROM reading_sessions WHERE date_str = ?",
            (date_str,),
        ).fetchone()[0]
        total_sec = conn.execute(
            "SELECT COALESCE(SUM(duration_sec), 0) FROM reading_sessions",
        ).fetchone()[0]
    return {"ok": True, "date": date_str, "today_duration_sec": day_total, "total_duration_sec": total_sec}


def _heatmap_level(duration_sec: int) -> int:
    if duration_sec <= 0:
        return 0
    if duration_sec < 15 * 60:
        return 1
    if duration_sec < 45 * 60:
        return 2
    if duration_sec < 90 * 60:
        return 3
    return 4


@router.get("/career")
def get_career_stats() -> dict[str, Any]:
    """聚合返回阅读生涯总览、日期热力图、连续阅读纪录、近 14 日节奏、关键词云与文件夹知识分布。"""
    today = datetime.now().date()
    today_str = today.strftime("%Y-%m-%d")

    with db_session() as conn:
        papers = conn.execute(
            """
            SELECT id, title, title_zh, venue, year, abstract, page_count, read_status, read_progress,
                   glossary_json, created_at
            FROM papers
            """
        ).fetchall()

        folders = conn.execute("SELECT id, name, parent_id, color FROM folders ORDER BY sort_order ASC").fetchall()
        pf_rows = conn.execute("SELECT paper_id, folder_id FROM paper_folders").fetchall()
        tag_rows = conn.execute(
            "SELECT pt.paper_id, t.name FROM paper_tags pt JOIN tags t ON t.id = pt.tag_id"
        ).fetchall()
        rs_rows = conn.execute(
            "SELECT paper_id, date_str, duration_sec, pages_viewed FROM reading_sessions"
        ).fetchall()
        hl_rows = conn.execute("SELECT paper_id, COUNT(*) AS cnt FROM highlights GROUP BY paper_id").fetchall()
        qa_live_count = int(conn.execute("SELECT COUNT(*) FROM chat_messages WHERE role = 'user'").fetchone()[0])
        hl_persisted = get_career_counter(conn, "total_highlights_created")
        qa_persisted = get_career_counter(conn, "total_ai_questions_asked")

    paper_map: dict[str, Any] = {p["id"]: p for p in papers}
    hl_by_paper = {r["paper_id"]: r["cnt"] for r in hl_rows}
    # 永久生涯计数：保留用户已删除的高亮与已删除对话中的历史提问总次数
    total_highlights = max(hl_persisted, sum(hl_by_paper.values()))
    qa_count = max(qa_persisted, qa_live_count)

    completed_papers = sum(1 for p in papers if p["read_status"] == "read")
    reading_papers = sum(1 for p in papers if p["read_status"] == "reading")
    total_papers = len(papers)
    total_pages_read = sum(
        round((p["page_count"] or 0) * ((100.0 if p["read_status"] == "read" else (p["read_progress"] or 0.0)) / 100.0))
        for p in papers
    )

    # 按天与按论文聚合阅读时长
    daily_sec: defaultdict[str, int] = defaultdict(int)
    daily_papers: defaultdict[str, dict[str, str]] = defaultdict(dict)
    paper_sec: defaultdict[str, int] = defaultdict(int)

    for rs in rs_rows:
        d = rs["date_str"]
        sec = int(rs["duration_sec"] or 0)
        pid = rs["paper_id"]
        daily_sec[d] += sec
        if pid:
            paper_sec[pid] += sec
            if pid in paper_map:
                daily_papers[d][pid] = paper_map[pid]["title"]

    total_duration_sec = sum(daily_sec.values())
    today_duration_sec = daily_sec.get(today_str, 0)

    # 连续阅读天数 Streak（今天尚未阅读则允许从昨天起算）
    active_dates = sorted(d for d, sec in daily_sec.items() if sec > 0)
    active_set = set(active_dates)

    current_streak = 0
    cursor = today if today_str in active_set else (today - timedelta(days=1))
    while cursor.strftime("%Y-%m-%d") in active_set:
        current_streak += 1
        cursor -= timedelta(days=1)

    longest_streak = 0
    if active_dates:
        parsed_days = [datetime.strptime(d, "%Y-%m-%d").date() for d in active_dates]
        run = 1
        longest_streak = 1
        for i in range(1, len(parsed_days)):
            if (parsed_days[i] - parsed_days[i - 1]).days == 1:
                run += 1
                longest_streak = max(longest_streak, run)
            else:
                run = 1

    # 过去 53 周完整日期热力图（从第 52 周前那个周一到今天）
    start_base = today - timedelta(days=364)
    start_monday = start_base - timedelta(days=start_base.weekday())
    heatmap: list[dict[str, Any]] = []
    cur = start_monday
    while cur <= today:
        ds = cur.strftime("%Y-%m-%d")
        sec = daily_sec.get(ds, 0)
        heatmap.append(
            {
                "date": ds,
                "duration_sec": sec,
                "minutes": round(sec / 60.0, 1),
                "level": _heatmap_level(sec),
                "papers": [{"id": pid, "title": t} for pid, t in list(daily_papers.get(ds, {}).items())[:4]],
            }
        )
        cur += timedelta(days=1)

    # 近 14 天节奏曲线
    recent_14d: list[dict[str, Any]] = []
    for offset in range(13, -1, -1):
        d_obj = today - timedelta(days=offset)
        ds = d_obj.strftime("%Y-%m-%d")
        sec = daily_sec.get(ds, 0)
        recent_14d.append(
            {
                "date": ds,
                "label": d_obj.strftime("%m/%d"),
                "minutes": round(sec / 60.0, 1),
                "duration_sec": sec,
            }
        )

    # 论文关键词云图：汇总标签 (x4)、术语表 (x3)、标题 (x2.5)、摘要 (x1)
    score_map: Counter[str] = Counter()
    display_map: dict[str, str] = {}
    paper_ids_by_kw: defaultdict[str, set[str]] = defaultdict(set)

    def _add_term(raw: str, w: float, pid: str) -> None:
        clean = raw.strip().strip("-_.,:;()[]")
        if len(clean) < 2 or clean.isdigit():
            return
        low = clean.lower()
        if low in EN_STOPWORDS or clean in ZH_STOPWORDS:
            return
        score_map[low] += w
        paper_ids_by_kw[low].add(pid)
        # 优先保留大写专有名词 / 原始展示形式
        prev = display_map.get(low)
        if not prev or (any(c.isupper() for c in clean) and not any(c.isupper() for c in prev)):
            display_map[low] = clean

    tags_by_paper: defaultdict[str, list[str]] = defaultdict(list)
    for tr in tag_rows:
        tags_by_paper[tr["paper_id"]].append(tr["name"])

    for p in papers:
        pid = p["id"]
        for tname in tags_by_paper.get(pid, []):
            _add_term(tname, 4.5, pid)

        if p["glossary_json"]:
            try:
                g = json.loads(p["glossary_json"])
                if isinstance(g, dict):
                    for k in list(g.keys())[:15]:
                        _add_term(str(k), 3.0, pid)
            except Exception:
                pass

        for title_field in (p["title"] or "", p["title_zh"] or ""):
            for tok in EN_TOKEN_RE.findall(title_field):
                _add_term(tok, 2.6, pid)
            for zh_tok in _extract_zh_terms(title_field):
                _add_term(zh_tok, 2.6, pid)

        abs_txt = p["abstract"] or ""
        if abs_txt:
            seen_in_abs: set[str] = set()
            for tok in EN_TOKEN_RE.findall(abs_txt):
                low = tok.lower()
                if low not in seen_in_abs:
                    _add_term(tok, 1.0, pid)
                    seen_in_abs.add(low)
            for zh_tok in _extract_zh_terms(abs_txt):
                if zh_tok not in seen_in_abs:
                    _add_term(zh_tok, 1.2, pid)
                    seen_in_abs.add(zh_tok)

    top_kws = score_map.most_common(42)
    max_score = top_kws[0][1] if top_kws else 1.0
    min_score = top_kws[-1][1] if top_kws else 0.0
    span = max(0.5, max_score - min_score)
    keyword_cloud = [
        {
            "text": display_map.get(k, k),
            "count": int(round(sc)),
            "weight": round(1.0 + ((sc - min_score) / span) * 9.0, 2),
            "paper_count": len(paper_ids_by_kw[k]),
            "paper_ids": sorted(paper_ids_by_kw[k]),
        }
        for k, sc in top_kws
    ]

    # 构建 3 层星系级知识图谱（中心枢纽 + 学科大类/核心主题一级星系 + 细分关键词二级节点 + 共现连线）
    graph_nodes: list[dict[str, Any]] = [
        {
            "id": "__root__",
            "text": "我的研究图谱",
            "count": total_papers,
            "weight": 10.0,
            "paper_count": total_papers,
            "tier": 0,
            "paper_ids": [],
        }
    ]

    # 预先聚合文件夹下含子目录的全量论文集，挑出有文献的一级学科大类与活跃研究方向作一级锚点
    f_children: defaultdict[str, list[str]] = defaultdict(list)
    for f in folders:
        if f["parent_id"]:
            f_children[f["parent_id"]].append(f["id"])
    f_direct: defaultdict[str, set[str]] = defaultdict(set)
    for pf in pf_rows:
        f_direct[pf["folder_id"]].add(pf["paper_id"])

    def _desc_pids(fid: str) -> set[str]:
        acc = set(f_direct.get(fid, set()))
        for cid in f_children.get(fid, []):
            acc.update(_desc_pids(cid))
        return acc

    tier1_items: list[dict[str, Any]] = []
    used_low: set[str] = set()
    # 先选有论文的一级根目录作高阶学科锚点（最多 4 个）
    for f in folders:
        if f["parent_id"] is not None:
            continue
        pids = _desc_pids(f["id"])
        if not pids:
            continue
        name = f["name"].strip()
        if name.lower() in used_low:
            continue
        used_low.add(name.lower())
        tier1_items.append(
            {
                "text": name,
                "count": max(3, len(pids) * 4),
                "weight": min(9.5, 5.5 + len(pids) * 0.8),
                "paper_count": len(pids),
                "paper_ids": sorted(pids),
            }
        )
        if len(tier1_items) >= 4:
            break

    # 若文件夹锚点不足 5 个，用最高权重的关键词补齐到 4–6 个一级核心主题
    for kw in keyword_cloud:
        if len(tier1_items) >= 5:
            break
        if kw["text"].lower() in used_low:
            continue
        used_low.add(kw["text"].lower())
        tier1_items.append(kw)

    tier2_items: list[dict[str, Any]] = []
    for kw in keyword_cloud:
        if kw["text"].lower() in used_low:
            continue
        used_low.add(kw["text"].lower())
        tier2_items.append(kw)
        if len(tier2_items) >= 18:
            break

    tier1_ids: list[str] = []
    for idx_t1, item in enumerate(tier1_items):
        nid = f"t1_{idx_t1}"
        tier1_ids.append(nid)
        graph_nodes.append(
            {
                "id": nid,
                "text": item["text"],
                "count": item["count"],
                "weight": item["weight"],
                "paper_count": item["paper_count"],
                "tier": 1,
                "paper_ids": item["paper_ids"],
            }
        )

    tier2_ids: list[str] = []
    for idx_t2, item in enumerate(tier2_items):
        nid = f"t2_{idx_t2}"
        tier2_ids.append(nid)
        graph_nodes.append(
            {
                "id": nid,
                "text": item["text"],
                "count": item["count"],
                "weight": item["weight"],
                "paper_count": item["paper_count"],
                "tier": 2,
                "paper_ids": item["paper_ids"],
            }
        )

    graph_edges: list[dict[str, Any]] = []
    for nid in tier1_ids:
        graph_edges.append({"source": "__root__", "target": nid, "strength": 3, "kind": "hierarchy"})

    # 二级节点连向共现论文最多的一级核心锚点
    for idx_t2, item in enumerate(tier2_items):
        sub_pids = set(item["paper_ids"])
        best_parent = "__root__"
        best_shared = 0
        for idx_t1, t1 in enumerate(tier1_items):
            shared = len(sub_pids & set(t1["paper_ids"]))
            if shared > best_shared:
                best_shared = shared
                best_parent = f"t1_{idx_t1}"
        graph_edges.append({"source": best_parent, "target": f"t2_{idx_t2}", "strength": max(1, best_shared), "kind": "hierarchy"})

    # 补充精选跨分支同篇共现关联边（上限 18 条，保持网络灵动感同时不致成毛球）
    cooccur_candidates: list[tuple[int, str, str]] = []
    all_non_root = [(nid, set(item["paper_ids"])) for nid, item in zip(tier1_ids + tier2_ids, tier1_items + tier2_items)]
    existing_pairs = {(e["source"], e["target"]) for e in graph_edges} | {(e["target"], e["source"]) for e in graph_edges}
    for i in range(len(all_non_root)):
        for j in range(i + 1, len(all_non_root)):
            id_a, pids_a = all_non_root[i]
            id_b, pids_b = all_non_root[j]
            if (id_a, id_b) in existing_pairs:
                continue
            shared = len(pids_a & pids_b)
            if shared > 0:
                cooccur_candidates.append((shared, id_a, id_b))
    cooccur_candidates.sort(key=lambda x: x[0], reverse=True)
    for shared, id_a, id_b in cooccur_candidates[:18]:
        graph_edges.append({"source": id_a, "target": id_b, "strength": shared, "kind": "cooccur"})

    # 计算近 14 日节奏统计摘要
    r14_total = round(sum(d["minutes"] for d in recent_14d), 1)
    r14_active_days = sum(1 for d in recent_14d if d["duration_sec"] > 0)
    r14_avg = round(r14_total / max(1, r14_active_days), 1) if r14_active_days else 0.0
    peak_entry = max(recent_14d, key=lambda d: d["minutes"], default={"label": "--", "minutes": 0.0})
    rhythm_14d_summary = {
        "total_minutes": r14_total,
        "active_days": r14_active_days,
        "active_avg_minutes": r14_avg,
        "peak_day": peak_entry["label"],
        "peak_minutes": peak_entry["minutes"],
        "daily_goal_minutes": 30,
        "today_minutes": recent_14d[-1]["minutes"] if recent_14d else 0.0,
    }

    # 根文件夹知识分布
    folder_children: defaultdict[str, list[str]] = defaultdict(list)
    for f in folders:
        if f["parent_id"]:
            folder_children[f["parent_id"]].append(f["id"])

    papers_by_folder: defaultdict[str, set[str]] = defaultdict(set)
    for pf in pf_rows:
        papers_by_folder[pf["folder_id"]].add(pf["paper_id"])

    def _collect_desc_papers(fid: str) -> set[str]:
        res = set(papers_by_folder.get(fid, set()))
        for cid in folder_children.get(fid, []):
            res.update(_collect_desc_papers(cid))
        return res

    folder_stats = []
    for f in folders:
        if f["parent_id"] is not None:
            continue
        pids = _collect_desc_papers(f["id"])
        folder_stats.append(
            {
                "id": f["id"],
                "name": f["name"],
                "color": f["color"],
                "total": len(pids),
                "completed": sum(1 for pid in pids if pid in paper_map and paper_map[pid]["read_status"] == "read"),
                "duration_sec": sum(paper_sec.get(pid, 0) for pid in pids),
            }
        )

    # 精读时长排行榜
    top_papers = []
    for p in sorted(
        papers,
        key=lambda x: (paper_sec.get(x["id"], 0), x["read_progress"] or 0.0),
        reverse=True,
    )[:8]:
        top_papers.append(
            {
                "id": p["id"],
                "title": p["title"],
                "title_zh": p["title_zh"] or "",
                "venue": p["venue"] or "",
                "year": p["year"],
                "read_status": p["read_status"],
                "read_progress": p["read_progress"] or 0.0,
                "duration_sec": paper_sec.get(p["id"], 0),
                "highlight_count": hl_by_paper.get(p["id"], 0),
            }
        )

    return {
        "overview": {
            "completed_papers": completed_papers,
            "reading_papers": reading_papers,
            "total_papers": total_papers,
            "total_duration_sec": total_duration_sec,
            "today_duration_sec": today_duration_sec,
            "current_streak_days": current_streak,
            "longest_streak_days": longest_streak,
            "total_pages_read": total_pages_read,
            "total_highlights": total_highlights,
            "total_ai_questions": qa_count,
        },
        "heatmap": heatmap,
        "recent_14d": recent_14d,
        "rhythm_14d_summary": rhythm_14d_summary,
        "keyword_cloud": keyword_cloud,
        "keyword_graph": {"nodes": graph_nodes, "edges": graph_edges},
        "folder_stats": folder_stats,
        "top_papers": top_papers,
    }
