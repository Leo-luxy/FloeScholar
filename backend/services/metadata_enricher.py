"""arXiv、OpenAlex、CrossRef 与 AI 首页兜底的元数据精准校验与补全服务。"""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import httpx

from .llm_gateway import chat_completion, resolve_endpoint_with_auto_local
from .pdf_layout_engine import extract_pdf_frontmatter, is_junk_title

_GROUNDING_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "via", "based",
    "using", "study", "analysis", "research", "evidence", "china", "chinese",
    "model", "models", "effect", "effects", "impact", "role", "empirical",
}


def compute_pdf_content_grounding(candidate_title: str, frontmatter_text: str) -> float:
    """计算候选标题在 PDF 前两页正文中的真实词元/双字接地重合率（0.0–1.0）。"""
    fm = re.sub(r"[\s\ue000-\uf8ff]+", "", unicodedata.normalize("NFKC", frontmatter_text or "").lower())
    # 纯扫描无嵌入文字 PDF 无法做文本比对，直接放行
    if len(fm) < 80:
        return 1.0
    title_norm = unicodedata.normalize("NFKC", candidate_title or "").strip().lower()
    if not title_norm:
        return 0.0

    # 中文双字词元切分 + 英文实义词元
    cjk_chars = re.findall(r"[\u4e00-\u9fff]", title_norm)
    cjk_bigrams = [cjk_chars[i] + cjk_chars[i + 1] for i in range(len(cjk_chars) - 1)]
    en_tokens = [
        tok for tok in re.findall(r"[a-z0-9]{3,}", title_norm)
        if tok not in _GROUNDING_STOPWORDS and not tok.isdigit()
    ]
    if not en_tokens:
        en_tokens = [tok for tok in re.findall(r"[a-z0-9]{3,}", title_norm) if not tok.isdigit()]

    units = cjk_bigrams + en_tokens
    if not units:
        title_compact = re.sub(r"[\s\-_:：,，.。()（）\[\]\"'‘’“”?？!！/]+", "", title_norm)
        return 1.0 if len(title_compact) >= 3 and title_compact in fm else 0.0

    hits = sum(1 for u in units if u in fm)
    return hits / len(units)


def is_title_grounded_in_pdf(candidate_title: str, frontmatter_text: str, min_ratio: float = 0.50) -> bool:
    """判断候选标题是否真实属于该 PDF 前两页内容，严防错配历史文献或无关检索结果。"""
    if is_junk_title(candidate_title):
        return False
    return compute_pdf_content_grounding(candidate_title, frontmatter_text) >= min_ratio


def _norm_title(s: str) -> str:
    return re.sub(r"[\s\-_:：,，.。()（）\[\]\"'‘’“”?？!！/]+", "", (s or "").lower())


def compute_title_similarity(title_a: str, title_b: str) -> float:
    """计算中英文论文标题归一化相似度（0.0–1.0），用于拦截跨语种或无关文献错配。"""
    na = _norm_title(title_a)
    nb = _norm_title(title_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # 词/字符序列相似度
    seq = SequenceMatcher(None, na, nb).ratio()
    # 英文词级 Jaccard + 中文字符集合重叠
    toks_a = set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]", na))
    toks_b = set(re.findall(r"[a-z0-9]{2,}|[\u4e00-\u9fff]", nb))
    if not toks_a or not toks_b:
        return seq
    jaccard = len(toks_a & toks_b) / len(toks_a | toks_b)
    contain = 0.0
    if len(na) >= 8 and len(nb) >= 8 and (na in nb or nb in na):
        contain = min(len(na), len(nb)) / max(len(na), len(nb))
        contain = max(contain, 0.78) if min(len(na), len(nb)) / max(len(na), len(nb)) >= 0.55 else contain
    return max(seq * 0.65 + jaccard * 0.35, contain)


async def enrich_metadata_from_arxiv(arxiv_id: str, timeout: float = 12.0) -> dict[str, Any] | None:
    clean_id = re.sub(r"v\d+$", "", arxiv_id.strip())
    if not clean_id:
        return None
    url = f"https://export.arxiv.org/api/query?id_list={clean_id}"
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                return None
        root = ET.fromstring(resp.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        entry = root.find("atom:entry", ns)
        if entry is None:
            return None
        title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ns) or "")).strip()
        summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", ns) or "")).strip()
        published = entry.findtext("atom:published", "", ns) or ""
        year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
        authors = [
            a.findtext("atom:name", "", ns).strip()
            for a in entry.findall("atom:author", ns)
            if a.findtext("atom:name", "", ns)
        ]
        if not title or title == "Error":
            return None
        return {
            "title": title,
            "authors": authors,
            "year": year,
            "abstract": summary,
            "venue": "arXiv",
            "source": "ARXIV",
            "match_source": "arXiv",
        }
    except Exception:
        return None


def _parse_openalex_work(work: dict[str, Any]) -> dict[str, Any] | None:
    title = (work.get("title") or "").strip()
    if not title:
        return None
    authors = [
        (auth.get("author") or {}).get("display_name", "").strip()
        for auth in (work.get("authorships") or [])
        if (auth.get("author") or {}).get("display_name")
    ]
    year = work.get("publication_year")
    loc = work.get("primary_location") or {}
    source_obj = loc.get("source") or {}
    venue = (source_obj.get("display_name") or "").strip()
    doi = (work.get("doi") or "").replace("https://doi.org/", "").strip()
    return {
        "title": title,
        "authors": authors[:15],
        "year": int(year) if isinstance(year, int) else None,
        "venue": venue,
        "doi": doi,
        "match_source": "OpenAlex",
    }


async def enrich_metadata_from_openalex(
    title: str = "",
    doi: str = "",
    timeout: float = 12.0,
    min_similarity: float = 0.72,
) -> dict[str, Any] | None:
    """通过 DOI 精确命中或标题检索 OpenAlex（严格相似度 >= 0.72 校验，彻底防止跨篇错配）。"""
    if not title and not doi:
        return None
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            clean_title = (title or "").strip()
            has_valid_title = bool(clean_title and not is_junk_title(clean_title) and len(clean_title) >= 6)
            if doi:
                clean_doi = doi.strip().replace("https://doi.org/", "")
                resp = await client.get(f"https://api.openalex.org/works/https://doi.org/{clean_doi}")
                if resp.status_code == 200:
                    parsed = _parse_openalex_work(resp.json())
                    if parsed and (
                        not has_valid_title
                        or compute_title_similarity(clean_title, parsed["title"]) >= min_similarity
                    ):
                        return parsed
            if has_valid_title:
                resp = await client.get(
                    "https://api.openalex.org/works",
                    params={"search": clean_title[:160], "per-page": 5},
                )
                if resp.status_code == 200:
                    results = resp.json().get("results") or []
                    best_meta: dict[str, Any] | None = None
                    best_score = 0.0
                    for w in results:
                        cand = _parse_openalex_work(w)
                        if not cand:
                            continue
                        sim = compute_title_similarity(clean_title, cand["title"])
                        if sim > best_score:
                            best_score = sim
                            best_meta = cand
                    if best_meta and best_score >= min_similarity:
                        return best_meta
    except Exception:
        return None
    return None


def _parse_crossref_item(item: dict[str, Any]) -> dict[str, Any] | None:
    titles = item.get("title") or []
    title = re.sub(r"\s+", " ", str(titles[0])).strip() if titles else ""
    if not title:
        return None
    authors: list[str] = []
    for a in item.get("author") or []:
        given = (a.get("given") or "").strip()
        family = (a.get("family") or "").strip()
        full = f"{given} {family}".strip() if (given or family) else (a.get("name") or "").strip()
        if full:
            authors.append(full)
    year = None
    for k in ("published-print", "published-online", "issued", "created"):
        dp = (item.get(k) or {}).get("date-parts") or []
        if dp and isinstance(dp[0], list) and dp[0] and isinstance(dp[0][0], int):
            year = dp[0][0]
            break
    container = item.get("container-title") or []
    venue = str(container[0]).strip() if container else ""
    doi = (item.get("DOI") or "").strip()
    return {
        "title": title,
        "authors": authors[:15],
        "year": year,
        "venue": venue,
        "doi": doi,
        "match_source": "CrossRef",
    }


async def enrich_metadata_from_crossref(
    title: str = "",
    doi: str = "",
    timeout: float = 12.0,
    min_similarity: float = 0.72,
) -> dict[str, Any] | None:
    """CrossRef 元数据检索（DOI 精确查或 5 条候选标题 >= 0.72 相似度校验）。"""
    if not title and not doi:
        return None
    headers = {"User-Agent": "FloeScholar/1.0 (mailto:floescholar@localhost)"}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
            clean_title = (title or "").strip()
            has_valid_title = bool(clean_title and not is_junk_title(clean_title) and len(clean_title) >= 6)
            if doi:
                clean_doi = doi.strip().replace("https://doi.org/", "")
                r = await client.get(f"https://api.crossref.org/works/{clean_doi}")
                if r.status_code == 200:
                    parsed = _parse_crossref_item(r.json().get("message") or {})
                    if parsed and (
                        not has_valid_title
                        or compute_title_similarity(clean_title, parsed["title"]) >= min_similarity
                    ):
                        return parsed
            if has_valid_title:
                r = await client.get(
                    "https://api.crossref.org/works",
                    params={"query.title": clean_title[:160], "rows": 5},
                )
                if r.status_code == 200:
                    items = (r.json().get("message") or {}).get("items") or []
                    best_meta: dict[str, Any] | None = None
                    best_score = 0.0
                    for it in items:
                        cand = _parse_crossref_item(it)
                        if not cand:
                            continue
                        sim = compute_title_similarity(clean_title, cand["title"])
                        if sim > best_score:
                            best_score = sim
                            best_meta = cand
                    if best_meta and best_score >= min_similarity:
                        return best_meta
    except Exception:
        return None
    return None


CANONICAL_TAG_SYNONYMS: dict[str, str] = {
    # 注意力与行为金融
    "attention": "投资者关注",
    "investor attention": "投资者关注",
    "limited attention": "投资者关注",
    "注意力": "投资者关注",
    "有限注意力": "投资者关注",
    "投资者关注": "投资者关注",
    "behavioral finance": "行为金融",
    "情绪": "行为金融",
    "投资者情绪": "行为金融",
    "行为金融": "行为金融",
    # 投资者群体与交易行为
    "散户投资者": "投资者行为",
    "个人投资者": "投资者行为",
    "中小投资者": "投资者行为",
    "散户操纵": "投资者行为",
    "机构投资者": "投资者行为",
    "retail investors": "投资者行为",
    "institutional investors": "投资者行为",
    "交易行为": "投资者行为",
    "投资者行为": "投资者行为",
    # 交易制度、市场监管与涨跌停
    "监管": "交易制度与监管",
    "政府监管": "交易制度与监管",
    "监管改革": "交易制度与监管",
    "金融监管": "交易制度与监管",
    "新证券法": "交易制度与监管",
    "证券法": "交易制度与监管",
    "涨跌停制度": "交易制度与监管",
    "涨跌停交易制度": "交易制度与监管",
    "涨停事件": "交易制度与监管",
    "交易制度": "交易制度与监管",
    "交易制度与监管": "交易制度与监管",
    # 信息披露与市场效率
    "交易公开信息": "信息披露与效率",
    "龙虎榜": "信息披露与效率",
    "信息披露": "信息披露与效率",
    "信息不对称": "信息披露与效率",
    "信息效率": "信息披露与效率",
    "市场反应": "信息披露与效率",
    "知情交易": "信息披露与效率",
    "信息披露与效率": "信息披露与效率",
    # 资产定价与市场异象
    "statistical arbitrage": "资产定价与异象",
    "统计套利": "资产定价与异象",
    "均值反转": "资产定价与异象",
    "资产定价": "资产定价与异象",
    "收益预测": "资产定价与异象",
    "资金流向": "资产定价与异象",
    "处置效应": "资产定价与异象",
    "资产定价与异象": "资产定价与异象",
    # 市场、公司与衍生品
    "中国市场": "中国A股",
    "中国a股": "中国A股",
    "a股": "中国A股",
    "a股市场": "中国A股",
    "chinese stock market": "中国A股",
    "中国a股市场": "中国A股",
    "股票拆分": "公司金融",
    "公司行为": "公司金融",
    "corporate actions": "公司金融",
    "stock splits": "公司金融",
    "公司金融": "公司金融",
    "期货持仓": "期货与衍生品",
    "期货持仓量": "期货与衍生品",
    "商品期货": "期货与衍生品",
    "衍生品": "期货与衍生品",
    "期货与衍生品": "期货与衍生品",
    # 实证方法
    "自然实验": "因果识别与实证",
    "准自然实验": "因果识别与实证",
    "双重差分": "因果识别与实证",
    "did": "因果识别与实证",
    "因果识别与实证": "因果识别与实证",
    # 人工智能、深度学习与文档智能
    "transformers": "Transformer",
    "transformer": "Transformer",
    "llm": "LLM",
    "llms": "LLM",
    "large language model": "LLM",
    "large language models": "LLM",
    "大语言模型": "LLM",
    "self-attention": "注意力机制",
    "attention mechanism": "注意力机制",
    "自注意力": "注意力机制",
    "多头注意力": "注意力机制",
    "注意力机制": "注意力机制",
    "序列转导": "自然语言处理",
    "机器翻译": "自然语言处理",
    "machine translation": "自然语言处理",
    "sequence transduction": "自然语言处理",
    "nlp": "自然语言处理",
    "natural language processing": "自然语言处理",
    "自然语言处理": "自然语言处理",
    "pdf-layout": "文档智能",
    "版面分析": "文档智能",
    "文档理解": "文档智能",
    "pdf翻译": "文档智能",
    "文档智能": "文档智能",
}


def normalize_canonical_tag(raw: str) -> str:
    """将中英文同义词、大小写变体与细碎关键词统一归一化为高共性规范标签。"""
    s = unicodedata.normalize("NFKC", str(raw or "")).strip()
    s = re.sub(r"[《》\"'‘’“”#]+", "", s)
    s = re.sub(r"\s+", " ", s).strip(" .。:：;；,，()（）[]")
    if not s:
        return ""
    low = s.lower()
    if low in CANONICAL_TAG_SYNONYMS:
        return CANONICAL_TAG_SYNONYMS[low]
    # 保留标准全大写缩写（如 LLM / RAG / OCR / CNN / GNN）
    if s.upper() in {"LLM", "RAG", "OCR", "CNN", "GNN"}:
        return s.upper()
    return s


async def extract_metadata_with_llm(
    frontmatter_text: str,
    filename_hint: str = "",
    existing_tags: list[str] | None = None,
) -> dict[str, Any] | None:
    """使用已配置 AI 从 PDF 前两页正文精准抽取真实论文标题、作者、年份、期刊、摘要与高共性标签。"""
    text = (frontmatter_text or "").strip()
    if len(text) < 40:
        return None
    cfg = await resolve_endpoint_with_auto_local("summary")
    if cfg is None:
        return None

    hint_line = f"原始文件名线索（仅供参考，一切以论文首页正文为准）：{filename_hint}\n" if filename_hint else ""
    pool_line = (
        f"当前论文库已有共性标签池（请优先复用以下标签，保持跨文献共性，避免另起新名或中英混杂）：{', '.join(existing_tags[:30])}\n"
        if existing_tags
        else ""
    )
    prompt = (
        "请仔细阅读下面学术论文前两页文本，精确识别并返回真实论文元数据 JSON：\n"
        "- 必须以论文首页正文实际显示的标题、作者、摘要和关键词为准；\n"
        "- 严禁返回期刊刊头名（如'金融研究'、'管理科学学报'）、文件名、'source'或文本中不存在的论文；\n"
        "- 若原文文件名或旧标题与论文正文不符，请直接忽略旧标题；\n"
        "- tags 字段严格只输出 2–3 个高跨文献共性的规范学科/主题标签（不含 #，每个 2–8 字；优先复用已有共性标签池或使用中位粒度范畴如“投资者行为”“交易制度与监管”“信息披露与效率”“资产定价与异象”“公司金融”“中国A股”“Transformer”，严禁同时给英文+中文同义词，严禁生造单篇过细碎词）。\n"
        f"{pool_line}"
        '无需冗长推导，直接严格返回 JSON 对象：{"title": "完整准确论文标题(含副标题)", "authors": ["作者1", "作者2"], "year": 2024, "venue": "期刊或会议名", "doi": "", "arxiv_id": "", "abstract": "一两句话或原文摘要", "tags": ["共性标签1", "共性标签2"]}\n\n'
        f"{hint_line}"
        f"论文首页原文摘录：\n{text[:2200]}"
    )
    try:
        res = await chat_completion(
            cfg,
            [{"role": "user", "content": prompt}],
            task_type="summary",
            temperature=0.1,
            max_tokens=2400,
            response_json=True,
        )
        raw = (res.get("content") or "").strip()
        m = re.search(r"\{[\s\S]*\}", raw)
        if not m:
            return None
        obj = json.loads(m.group(0))
        title = str(obj.get("title") or "").strip()
        if not is_title_grounded_in_pdf(title, text, min_ratio=0.45):
            return None
        authors = [str(a).strip() for a in (obj.get("authors") or []) if str(a).strip()][:15]
        yr_raw = obj.get("year")
        year = int(yr_raw) if isinstance(yr_raw, int) or (isinstance(yr_raw, str) and yr_raw.isdigit()) else None
        raw_tags = obj.get("tags") or []
        tags = []
        if isinstance(raw_tags, list):
            for t in raw_tags:
                ct = normalize_canonical_tag(str(t))
                if 2 <= len(ct) <= 20 and ct not in tags:
                    tags.append(ct)
        return {
            "title": title,
            "authors": authors,
            "year": year,
            "venue": str(obj.get("venue") or "").strip(),
            "doi": str(obj.get("doi") or "").strip(),
            "arxiv_id": str(obj.get("arxiv_id") or "").strip(),
            "abstract": str(obj.get("abstract") or "").strip(),
            "tags": tags[:3],
            "match_source": f"AI 首页核验 ({cfg.get('model', 'LLM')})",
        }
    except Exception:
        return None


def _clean_tags_list(items: list[str], title_fallback: str = "", limit: int = 3) -> list[str]:
    cleaned: list[str] = []
    seen_low: set[str] = set()
    ban = {"研究", "分析", "实证", "论文", "引言", "摘要", "关键词", "机制", "效应", "基于"}
    for raw in items:
        t = normalize_canonical_tag(str(raw or ""))
        low = t.lower()
        if not (2 <= len(t) <= 20) or t.isdigit() or t in ban or low in seen_low:
            continue
        seen_low.add(low)
        cleaned.append(t)
        if len(cleaned) >= limit:
            return cleaned

    # 离线且 PDF 无显式关键词时的兜底标签提炼（按中文虚词切分，禁止机械按 6 字截断汉字词组）
    if not cleaned and title_fallback:
        zh_split = re.compile(
            r"(?:——+|—{2,}|—|：|:|、|，|。|；|？|\?|\(|\)|（|）|吗|呢|与|和|及|对|的|中|在|下|了|着|于|"
            r"基于|来自|面向|关于|通过|利用|研究|分析|探讨|检验|实证|理论|影响|机制|视角|证据|成效|预测力)+"
        )
        raw_cands: list[str] = []
        raw_cands.extend(re.findall(r"[A-Za-z][A-Za-z0-9\-]{3,}", title_fallback))
        for blk in re.findall(r"[\u4e00-\u9fff——：、，。；？吗与和及对的中在下着于]+", title_fallback):
            for seg in zh_split.split(blk):
                seg = seg.strip()
                if 2 <= len(seg) <= 8:
                    raw_cands.append(seg)
        for tok in raw_cands:
            norm_tok = normalize_canonical_tag(tok)
            low = norm_tok.lower()
            if not (2 <= len(norm_tok) <= 20) or norm_tok in ban or low in _GROUNDING_STOPWORDS or low in seen_low:
                continue
            seen_low.add(low)
            cleaned.append(norm_tok)
            if len(cleaned) >= limit:
                break
    return cleaned[:limit]


async def verify_and_enrich_pdf_metadata(
    pdf_path: Path,
    original_filename: str = "",
    existing_meta: dict[str, Any] | None = None,
    enable_external: bool = True,
    existing_tags: list[str] | None = None,
) -> dict[str, Any]:
    """统一执行 PDF 首页视觉解析 + 内容接地强校验 + AI 首页核验 + 公开库交叉验证 + 高共性标签生成。"""
    fm = await asyncio.to_thread(extract_pdf_frontmatter, pdf_path, original_filename)
    fm_text = fm.get("frontmatter_text", "") or ""
    fm_title = (fm.get("title") or "").strip()
    fm_arxiv = (fm.get("arxiv_id") or "").strip()
    fm_doi = (fm.get("doi") or "").strip()
    fm_keywords = list(fm.get("keywords") or [])
    fm_abstract = (fm.get("abstract") or "").strip()
    fm_year = fm.get("year")

    existing = dict(existing_meta or {})
    ex_title = (existing.get("title") or "").strip()
    # 校验传入/库内已有标题是否与 PDF 前两页内容一致
    replaced_ungrounded = False
    if ex_title and not is_title_grounded_in_pdf(ex_title, fm_text, min_ratio=0.45):
        replaced_ungrounded = True
        for k in ("title", "title_zh", "authors", "year", "venue", "doi", "abstract"):
            existing.pop(k, None)

    sources_used: list[str] = []
    meta: dict[str, Any] = {}
    if not is_junk_title(fm_title):
        meta["title"] = fm_title
        sources_used.append("PDF 首页解析")
    if fm_arxiv or existing.get("arxiv_id"):
        meta["arxiv_id"] = fm_arxiv or existing.get("arxiv_id")
    if fm_doi:
        meta["doi"] = fm_doi
    if fm_year:
        meta["year"] = fm_year
    if fm_abstract:
        meta["abstract"] = fm_abstract

    # 对非预设的预填值保留合理来源（已通过接地校验）
    for k in ("title", "authors", "year", "venue", "doi", "abstract"):
        if existing.get(k) and not meta.get(k):
            meta[k] = existing[k]

    probe_arxiv = (meta.get("arxiv_id") or "").strip()
    ai_meta: dict[str, Any] | None = None

    # 1. 若有 arXiv ID 且外部增强开启，先拉取官方 arXiv 元数据
    ext_meta: dict[str, Any] | None = None
    if probe_arxiv:
        ext_meta = await enrich_metadata_from_arxiv(probe_arxiv)
        if ext_meta and not is_title_grounded_in_pdf(ext_meta.get("title", ""), fm_text, min_ratio=0.45):
            ext_meta = None

    # 2. 导入与校验默认自动走一遍 AI 首页核验（复用库内高频共性标签）
    need_llm = (not probe_arxiv) or (not ext_meta) or (not fm_keywords) or is_junk_title(meta.get("title", ""))
    if need_llm:
        ai_meta = await extract_metadata_with_llm(
            fm_text,
            filename_hint=fm_title or original_filename,
            existing_tags=existing_tags,
        )
        if ai_meta:
            sources_used.append(ai_meta.get("match_source") or "AI 首页核验")
            ai_title = ai_meta.get("title") or ""
            cur_title = meta.get("title") or ""
            if ai_title and is_title_grounded_in_pdf(ai_title, fm_text, min_ratio=0.45):
                # 优先选择包含副标题且同样接地于正文的完整标题
                if not cur_title or is_junk_title(cur_title) or (
                    compute_title_similarity(cur_title, ai_title) >= 0.72 and len(ai_title) >= len(cur_title)
                ) or compute_pdf_content_grounding(ai_title, fm_text) > compute_pdf_content_grounding(cur_title, fm_text) + 0.12:
                    meta["title"] = ai_title
            for k in ("authors", "year", "venue", "doi", "arxiv_id", "abstract"):
                if ai_meta.get(k) and (k == "authors" and not meta.get("authors") or not meta.get(k)):
                    meta[k] = ai_meta[k]

    # 3. 使用通过接地校验后的标题向 OpenAlex / CrossRef 交叉补全（必须通过 >=0.76 相似度 + PDF 内容接地校验）
    verified_title = (meta.get("title") or "").strip()
    verified_doi = (meta.get("doi") or "").strip()
    if enable_external and not ext_meta and (not is_junk_title(verified_title) or verified_doi):
        cand_ext = await enrich_metadata_from_openalex(title=verified_title, doi=verified_doi, min_similarity=0.76)
        if not cand_ext:
            cand_ext = await enrich_metadata_from_crossref(title=verified_title, doi=verified_doi, min_similarity=0.76)
        if cand_ext and is_title_grounded_in_pdf(cand_ext.get("title", ""), fm_text, min_ratio=0.48):
            if is_junk_title(verified_title) or compute_title_similarity(verified_title, cand_ext.get("title", "")) >= 0.76:
                ext_meta = cand_ext

    if ext_meta:
        sources_used.append(ext_meta.get("match_source") or "公开学术库")
        for k, v in ext_meta.items():
            if not v or k == "match_source":
                continue
            # 保留中文PDF原生提取的完整标题或更完整副标题，防止外部截断/错译标题覆盖
            if k == "title" and meta.get("title") and len(str(meta["title"])) > len(str(v)) and compute_title_similarity(str(meta["title"]), str(v)) >= 0.76:
                continue
            meta[k] = v

    # 优先使用 AI 归纳的高共性标签，再用归一化后的显式关键词补足到最多 3 个
    prioritized_tags = (ai_meta.get("tags", []) if ai_meta else []) + fm_keywords
    all_tags = _clean_tags_list(
        prioritized_tags,
        title_fallback=meta.get("title", ""),
        limit=3,
    )

    return {
        "frontmatter": fm,
        "meta": meta,
        "tags": all_tags,
        "sources_used": list(dict.fromkeys(sources_used)),
        "replaced_ungrounded": replaced_ungrounded,
    }
