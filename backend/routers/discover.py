"""多源学术文献检索引擎：谷歌学术(全学科 OpenAlex+CrossRef)、中国知网/中文学术、arXiv、Semantic Scholar、PubMed/EuropePMC。"""

from __future__ import annotations

import asyncio
import re
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any

import httpx
from fastapi import APIRouter, Query

router = APIRouter(prefix="/api", tags=["discover"])

HEADERS = {"User-Agent": "FloeScholar/1.0 (mailto:research@floescholar.local)"}


def _reconstruct_openalex_abstract(inv_idx: dict[str, list[int]] | None) -> str:
    if not inv_idx or not isinstance(inv_idx, dict):
        return ""
    pos_map: dict[int, str] = {}
    for word, positions in inv_idx.items():
        for pos in positions:
            pos_map[pos] = word
    if not pos_map:
        return ""
    tokens = [pos_map[i] for i in sorted(pos_map.keys())]
    cjk_count = sum(1 for t in tokens[:20] if re.search(r"[\u4e00-\u9fff]", t))
    joiner = "" if cjk_count >= 5 else " "
    return re.sub(r"\s+", " ", joiner.join(tokens)).strip()


def _make_external_links(title: str, doi: str, arxiv_id: str, web_url: str) -> dict[str, str]:
    q_title = urllib.parse.quote(title)
    clean_doi = doi.replace("https://doi.org/", "").strip()
    resolved_web = web_url or (
        f"https://arxiv.org/abs/{arxiv_id}"
        if arxiv_id
        else (f"https://doi.org/{clean_doi}" if clean_doi else f"https://scholar.google.com/scholar?q={q_title}")
    )
    return {
        "web_url": resolved_web,
        "scholar_url": f"https://scholar.google.com/scholar?q={q_title}",
        "cnki_url": f"https://kns.cnki.net/kns8s/defaultresult/index?kw={q_title}",
    }


def _build_bibtex(title: str, authors: list[str], year: int | None, venue: str, doi: str, arxiv_id: str) -> str:
    first_author = (authors[0].split()[-1] if authors else "paper").lower()
    first_author = re.sub(r"[^a-z0-9]", "", first_author) or "paper"
    key = f"{first_author}{year or ''}"
    author_str = " and ".join(authors) if authors else "Unknown"
    lines = [
        f"@article{{{key},",
        f"  title = {{{title}}},",
        f"  author = {{{author_str}}},",
    ]
    if venue:
        lines.append(f"  journal = {{{venue}}},")
    if year:
        lines.append(f"  year = {{{year}}},")
    if doi:
        lines.append(f"  doi = {{{doi}}},")
    if arxiv_id:
        lines.append(f"  eprint = {{{arxiv_id}}},")
    lines.append("}")
    return "\n".join(lines)


async def _search_arxiv(query: str, max_results: int = 8) -> list[dict[str, Any]]:
    url = "https://export.arxiv.org/api/query"
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    results: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
            resp = await client.get(url, params=params)
            if resp.status_code != 200:
                return []
        root = ET.fromstring(resp.text)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        for entry in root.findall("atom:entry", ns):
            raw_id = entry.findtext("atom:id", "", ns) or ""
            ax_id = raw_id.split("/abs/")[-1].strip() if "/abs/" in raw_id else ""
            title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", ns) or "")).strip()
            summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", ns) or "")).strip()
            published = entry.findtext("atom:published", "", ns) or ""
            year = int(published[:4]) if len(published) >= 4 and published[:4].isdigit() else None
            authors = [
                a.findtext("atom:name", "", ns).strip()
                for a in entry.findall("atom:author", ns)
                if a.findtext("atom:name", "", ns)
            ]
            cats = [c.attrib.get("term", "") for c in entry.findall("atom:category", ns) if c.attrib.get("term")]
            pdf_url = f"https://arxiv.org/pdf/{ax_id}.pdf" if ax_id else ""
            web_url = f"https://arxiv.org/abs/{ax_id}" if ax_id else ""
            if title:
                links = _make_external_links(title, "", ax_id, web_url)
                results.append(
                    {
                        "id": f"arxiv:{ax_id}",
                        "source": "ARXIV",
                        "source_label": "arXiv",
                        "arxiv_id": ax_id,
                        "doi": "",
                        "title": title,
                        "authors": authors,
                        "authors_detail": [{"name": a, "affiliation": ""} for a in authors],
                        "year": year,
                        "publication_date": published[:10],
                        "venue": "arXiv Preprint",
                        "volume_issue": "",
                        "abstract": summary,
                        "concepts": cats[:6],
                        "is_open_access": True,
                        "pdf_url": pdf_url,
                        "citation_count": None,
                        "bibtex": _build_bibtex(title, authors, year, "arXiv", "", ax_id),
                        **links,
                    }
                )
    except Exception:
        return []
    return results


async def _search_semantic_scholar(query: str, max_results: int = 8) -> list[dict[str, Any]]:
    url = "https://api.semanticscholar.org/graph/v1/paper/search"
    params = {
        "query": query,
        "limit": max_results,
        "fields": "title,authors,year,publicationDate,venue,abstract,citationCount,openAccessPdf,externalIds,url,fieldsOfStudy",
    }
    results: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
            resp = await client.get(url, params=params)
            if resp.status_code != 200:
                return []
        for item in resp.json().get("data") or []:
            title = (item.get("title") or "").strip()
            if not title:
                continue
            oa = item.get("openAccessPdf") or {}
            ext = item.get("externalIds") or {}
            ax_id = ext.get("ArXiv") or ""
            doi = ext.get("DOI") or ""
            pdf_url = oa.get("url") or (f"https://arxiv.org/pdf/{ax_id}.pdf" if ax_id else "")
            authors = [a.get("name", "") for a in (item.get("authors") or []) if a.get("name")]
            venue = item.get("venue") or ("arXiv" if ax_id else "Semantic Scholar")
            web_url = item.get("url") or ""
            links = _make_external_links(title, doi, ax_id, web_url)
            results.append(
                {
                    "id": f"s2:{item.get('paperId', '')}",
                    "source": "ARXIV" if ax_id else "S2",
                    "source_label": "Semantic Scholar",
                    "arxiv_id": ax_id,
                    "doi": doi,
                    "title": title,
                    "authors": authors,
                    "authors_detail": [{"name": a, "affiliation": ""} for a in authors],
                    "year": item.get("year"),
                    "publication_date": item.get("publicationDate") or "",
                    "venue": venue,
                    "volume_issue": "",
                    "abstract": item.get("abstract") or "",
                    "concepts": (item.get("fieldsOfStudy") or [])[:6],
                    "is_open_access": bool(pdf_url),
                    "pdf_url": pdf_url,
                    "citation_count": item.get("citationCount"),
                    "bibtex": _build_bibtex(title, authors, item.get("year"), venue, doi, ax_id),
                    **links,
                }
            )
    except Exception:
        return []
    return results


async def _search_openalex(query: str, max_results: int = 10, chinese_only: bool = False) -> list[dict[str, Any]]:
    """OpenAlex 全学科索引（涵盖谷歌学术主要期刊会议及中文核心/知网期刊文献）。"""
    url = "https://api.openalex.org/works"
    params: dict[str, Any] = {"search": query, "per-page": max_results}
    if chinese_only:
        params["filter"] = "language:zh"
    results: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
            resp = await client.get(url, params=params)
            if resp.status_code != 200:
                return []
        for w in resp.json().get("results") or []:
            title = (w.get("title") or "").strip()
            if not title:
                continue
            doi = (w.get("doi") or "").replace("https://doi.org/", "").strip()
            loc = w.get("primary_location") or {}
            src_obj = loc.get("source") or {}
            venue = (src_obj.get("display_name") or "").strip() or ("中文学术/知网" if chinese_only else "学术期刊")
            oa = w.get("open_access") or {}
            pdf_url = loc.get("pdf_url") or oa.get("oa_url") or ""
            if pdf_url and not (pdf_url.lower().endswith(".pdf") or "arxiv.org/pdf" in pdf_url.lower()):
                landing_oa = pdf_url
                pdf_url = ""
            else:
                landing_oa = ""
            web_url = loc.get("landing_page_url") or landing_oa or (f"https://doi.org/{doi}" if doi else "")
            authors_detail = []
            authors = []
            for au in (w.get("authorships") or [])[:15]:
                aname = (au.get("author") or {}).get("display_name", "").strip()
                if not aname:
                    continue
                insts = [i.get("display_name", "") for i in (au.get("institutions") or []) if i.get("display_name")]
                authors.append(aname)
                authors_detail.append({"name": aname, "affiliation": insts[0] if insts else ""})
            biblio = w.get("biblio") or {}
            vol_parts = [p for p in [biblio.get("volume") and f"Vol.{biblio['volume']}", biblio.get("issue") and f"No.{biblio['issue']}"] if p]
            abstract = _reconstruct_openalex_abstract(w.get("abstract_inverted_index"))
            concepts = [c.get("display_name", "") for c in (w.get("concepts") or [])[:6] if c.get("display_name")]
            ax_id = ""
            ids_obj = w.get("ids") or {}
            if "arxiv.org" in str(ids_obj.get("openalex", "")) or "10.48550/arXiv." in doi:
                m_ax = re.search(r"arXiv\.(\d{4}\.\d{4,5})", doi, re.IGNORECASE)
                if m_ax:
                    ax_id = m_ax.group(1)
                    if not pdf_url:
                        pdf_url = f"https://arxiv.org/pdf/{ax_id}.pdf"
            links = _make_external_links(title, doi, ax_id, web_url)
            results.append(
                {
                    "id": f"oa:{w.get('id', '').split('/')[-1]}",
                    "source": "CNKI" if chinese_only else "SCHOLAR",
                    "source_label": "中国知网 / 中文学术" if chinese_only else "谷歌学术索引 (OpenAlex)",
                    "arxiv_id": ax_id,
                    "doi": doi,
                    "title": title,
                    "authors": authors,
                    "authors_detail": authors_detail,
                    "year": w.get("publication_year"),
                    "publication_date": w.get("publication_date") or "",
                    "venue": venue,
                    "volume_issue": " ".join(vol_parts),
                    "abstract": abstract,
                    "concepts": concepts,
                    "is_open_access": bool(oa.get("is_oa") or pdf_url),
                    "pdf_url": pdf_url,
                    "citation_count": w.get("cited_by_count"),
                    "bibtex": _build_bibtex(title, authors, w.get("publication_year"), venue, doi, ax_id),
                    **links,
                }
            )
    except Exception:
        return []
    return results


async def _search_crossref(query: str, max_results: int = 8) -> list[dict[str, Any]]:
    url = "https://api.crossref.org/works"
    params = {"query": query, "rows": max_results}
    results: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
            resp = await client.get(url, params=params)
            if resp.status_code != 200:
                return []
        for item in (resp.json().get("message") or {}).get("items") or []:
            titles = item.get("title") or []
            title = (titles[0] if titles else "").strip()
            if not title:
                continue
            doi = (item.get("DOI") or "").strip()
            authors = []
            authors_detail = []
            for au in (item.get("author") or [])[:15]:
                name = f"{au.get('given', '')} {au.get('family', '')}".strip()
                if name:
                    aff = ((au.get("affiliation") or [{}])[0] or {}).get("name", "")
                    authors.append(name)
                    authors_detail.append({"name": name, "affiliation": aff})
            year = None
            pub_parts = ((item.get("published") or {}).get("date-parts") or [[]])[0]
            if pub_parts and isinstance(pub_parts[0], int):
                year = pub_parts[0]
            venue_list = item.get("container-title") or []
            venue = venue_list[0] if venue_list else (item.get("publisher") or "CrossRef")
            raw_abs = re.sub(r"<[^>]+>", " ", item.get("abstract") or "")
            raw_abs = re.sub(r"\s+", " ", raw_abs).strip()
            web_url = item.get("URL") or (f"https://doi.org/{doi}" if doi else "")
            links = _make_external_links(title, doi, "", web_url)
            results.append(
                {
                    "id": f"cr:{doi or title[:16]}",
                    "source": "SCHOLAR",
                    "source_label": "CrossRef / 出版社库",
                    "arxiv_id": "",
                    "doi": doi,
                    "title": title,
                    "authors": authors,
                    "authors_detail": authors_detail,
                    "year": year,
                    "publication_date": "-".join(str(x) for x in pub_parts) if pub_parts else "",
                    "venue": venue,
                    "volume_issue": item.get("volume") or "",
                    "abstract": raw_abs,
                    "concepts": (item.get("subject") or [])[:5],
                    "is_open_access": False,
                    "pdf_url": "",
                    "citation_count": item.get("is-referenced-by-count"),
                    "bibtex": _build_bibtex(title, authors, year, venue, doi, ""),
                    **links,
                }
            )
    except Exception:
        return []
    return results


async def _search_europe_pmc(query: str, max_results: int = 8) -> list[dict[str, Any]]:
    url = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
    params = {"query": query, "format": "json", "resultType": "core", "pageSize": max_results}
    results: list[dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
            resp = await client.get(url, params=params)
            if resp.status_code != 200:
                return []
        for item in (resp.json().get("resultList") or {}).get("result") or []:
            title = (item.get("title") or "").strip().rstrip(".")
            if not title:
                continue
            doi = (item.get("doi") or "").strip()
            pmcid = item.get("pmcid") or ""
            pmid = item.get("pmid") or ""
            authors = [a.strip() for a in (item.get("authorString") or "").split(",") if a.strip()][:15]
            year_str = str(item.get("pubYear") or "")
            year = int(year_str) if year_str.isdigit() else None
            venue = item.get("journalTitle") or "PubMed / EuropePMC"
            pdf_url = f"https://europepmc.org/backend/ptpmcrender.fcgi?accid={pmcid}&blobtype=pdf" if pmcid else ""
            web_url = (
                f"https://europepmc.org/article/PMC/{pmcid}" if pmcid else
                (f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "")
            )
            links = _make_external_links(title, doi, "", web_url)
            results.append(
                {
                    "id": f"epmc:{item.get('id', title[:12])}",
                    "source": "PUBMED",
                    "source_label": "PubMed / EuropePMC",
                    "arxiv_id": "",
                    "doi": doi,
                    "title": title,
                    "authors": authors,
                    "authors_detail": [{"name": a, "affiliation": ""} for a in authors],
                    "year": year,
                    "publication_date": item.get("firstPublicationDate") or "",
                    "venue": venue,
                    "volume_issue": item.get("journalVolume") or "",
                    "abstract": item.get("abstractText") or "",
                    "concepts": [],
                    "is_open_access": bool(pdf_url),
                    "pdf_url": pdf_url,
                    "citation_count": item.get("citedByCount"),
                    "bibtex": _build_bibtex(title, authors, year, venue, doi, ""),
                    **links,
                }
            )
    except Exception:
        return []
    return results


@router.get("/discover/search")
async def search_papers(
    q: str = Query(..., min_length=1),
    source: str = Query("all"),
) -> dict[str, Any]:
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", q))
    tasks = []
    if source == "arxiv":
        tasks = [_search_arxiv(q, 12)]
    elif source == "s2":
        tasks = [_search_semantic_scholar(q, 12)]
    elif source == "cnki":
        tasks = [_search_openalex(q, 14, chinese_only=True)]
    elif source == "google_scholar":
        tasks = [_search_openalex(q, 10, chinese_only=False), _search_crossref(q, 8)]
    elif source == "pubmed":
        tasks = [_search_europe_pmc(q, 12)]
    else:
        tasks = [
            _search_arxiv(q, 7),
            _search_semantic_scholar(q, 7),
            _search_openalex(q, 8, chinese_only=has_cjk),
        ]
        if not has_cjk:
            tasks.append(_search_crossref(q, 5))

    batches = await asyncio.gather(*tasks, return_exceptions=True)
    merged: list[dict[str, Any]] = []
    seen_titles: set[str] = set()
    for batch in batches:
        if isinstance(batch, Exception) or not isinstance(batch, list):
            continue
        for item in batch:
            norm_t = re.sub(r"[\W_]+", "", item["title"].lower())
            if not norm_t or norm_t in seen_titles:
                continue
            seen_titles.add(norm_t)
            merged.append(item)
    return {"results": merged}
