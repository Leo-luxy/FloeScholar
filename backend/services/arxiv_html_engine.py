"""arXiv 官方 HTML / ar5iv 源码级增强引擎与离线缓存。"""

from __future__ import annotations

import difflib
import re
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup

from .sentence_splitter import split_plain_text_into_sentences


async def fetch_arxiv_html(arxiv_id: str, cache_dir: Path, timeout_sec: float = 20.0) -> str | None:
    """拉取并离线缓存 arXiv 官方 HTML（若失败则回退 ar5iv）。"""
    clean_id = arxiv_id.strip()
    if not clean_id:
        return None
    cache_file = cache_dir / f"arxiv_{clean_id.replace('/', '_')}.html"
    if cache_file.exists() and cache_file.stat().st_size > 2000:
        return cache_file.read_text(encoding="utf-8", errors="ignore")

    urls = [
        f"https://arxiv.org/html/{clean_id}",
        f"https://ar5iv.labs.arxiv.org/html/{clean_id}",
    ]
    headers = {"User-Agent": "FloeScholar/1.0 (Academic Reader)"}
    async with httpx.AsyncClient(timeout=timeout_sec, follow_redirects=True, headers=headers) as client:
        for url in urls:
            try:
                resp = await client.get(url)
                if resp.status_code == 200 and "<article" in resp.text:
                    cache_file.write_text(resp.text, encoding="utf-8")
                    return resp.text
            except Exception:
                continue
    return None


def _extract_math_latex(tag: Any) -> str:
    """从 arXiv HTML 的 <math> 标签提取 alttext 属性中的原生 LaTeX。"""
    for math_el in tag.find_all("math"):
        alt = math_el.get("alttext")
        if alt:
            is_display = math_el.get("display") == "block"
            delim = "$$" if is_display else "$"
            math_el.replace_with(f" {delim}{alt.strip()}{delim} ")
    return re.sub(r"\s+", " ", tag.get_text(" ")).strip()


def enrich_parsed_with_arxiv_html(
    html_text: str,
    blocks: list[dict[str, Any]],
    sentences: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    """用 arXiv 官方 HTML 中的原生 LaTeX 公式与纯净文本补强本地 PDF 解析结果，保持 PDF 坐标映射完整。"""
    soup = BeautifulSoup(html_text, "lxml")
    article = soup.find("article") or soup.body
    if article is None:
        return blocks, sentences, False

    html_paragraphs: list[str] = []
    for p_tag in article.select("div.ltx_para > p.ltx_p, section.ltx_section p.ltx_p"):
        txt = _extract_math_latex(p_tag)
        if len(txt) > 25:
            html_paragraphs.append(txt)

    if not html_paragraphs:
        return blocks, sentences, False

    # 为每个段落块匹配最相似的 HTML 原生 LaTeX 段落，严格防止短块/作者栏误匹配
    enriched_count = 0
    for blk in blocks:
        if blk["block_type"] != "paragraph" or not blk.get("text_en") or len(blk["text_en"]) < 40:
            continue
        en_norm = re.sub(r"\W+", " ", blk["text_en"].lower()).strip()[:200]
        en_head_words = set(en_norm.split()[:8])
        if len(en_head_words) < 4:
            continue
        best_ratio = 0.0
        best_html_para = ""
        for hp in html_paragraphs:
            hp_norm = re.sub(r"\W+", " ", hp.lower()).strip()[:200]
            if not hp_norm:
                continue
            hp_head_words = set(hp_norm.split()[:8])
            if len(en_head_words & hp_head_words) < 4:
                continue
            sm = difflib.SequenceMatcher(None, en_norm, hp_norm)
            if sm.quick_ratio() < 0.78:
                continue
            ratio = sm.ratio()
            if ratio > best_ratio:
                best_ratio = ratio
                best_html_para = hp
        if best_ratio >= 0.85 and ("$" in best_html_para):
            blk["latex_or_html"] = best_html_para
            enriched_count += 1

    # 对独立公式块尝试提取 display equation LaTeX
    html_eqs = [_extract_math_latex(eq) for eq in article.select("table.ltx_equation, table.ltx_eqn_table")]
    if html_eqs:
        eq_blocks = [b for b in blocks if b["block_type"] == "equation"]
        for idx, eq_b in enumerate(eq_blocks):
            if idx < len(html_eqs) and "$" in html_eqs[idx]:
                eq_b["latex_or_html"] = html_eqs[idx]

    return blocks, sentences, enriched_count > 0
