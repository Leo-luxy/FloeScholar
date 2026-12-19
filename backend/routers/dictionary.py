"""内置离线英汉词典路由：学术词库 + macOS 原生 CoreServices DictionaryServices。"""

from __future__ import annotations

import ctypes
import ctypes.util
import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query

from ..config import PROJECT_ROOT

router = APIRouter(prefix="/api", tags=["dictionary"])

_LOCAL_GLOSSARY_PATH = Path(__file__).resolve().parent.parent / "data" / "academic_glossary.json"
GLOSSARY_PATH = (
    _LOCAL_GLOSSARY_PATH
    if _LOCAL_GLOSSARY_PATH.exists()
    else (PROJECT_ROOT / "backend" / "data" / "academic_glossary.json")
)

IRREGULAR_LEMMAS = {
    "ran": "run",
    "was": "be",
    "were": "be",
    "been": "be",
    "had": "have",
    "has": "have",
    "did": "do",
    "done": "do",
    "made": "make",
    "shown": "show",
    "showed": "show",
    "given": "give",
    "gave": "give",
    "taken": "take",
    "took": "take",
    "written": "write",
    "wrote": "write",
    "drawn": "draw",
    "drew": "draw",
    "found": "find",
    "built": "build",
    "learnt": "learn",
    "learned": "learn",
    "trained": "train",
    "scaled": "scale",
    "computed": "compute",
    "projected": "project",
    "concatenated": "concatenate",
    "embeddings": "embedding",
    "transformers": "transformer",
}


@lru_cache(maxsize=1)
def _load_academic_glossary() -> dict[str, dict[str, str]]:
    if GLOSSARY_PATH.exists():
        try:
            return json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


class _CFRange(ctypes.Structure):
    _fields_ = [("location", ctypes.c_long), ("length", ctypes.c_long)]


@lru_cache(maxsize=1)
def _init_macos_dcs():
    try:
        cf = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreFoundation"))
        cs = ctypes.cdll.LoadLibrary(ctypes.util.find_library("CoreServices"))
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFStringGetLength.restype = ctypes.c_long
        cf.CFStringGetLength.argtypes = [ctypes.c_void_p]
        cf.CFStringGetMaximumSizeForEncoding.restype = ctypes.c_long
        cf.CFStringGetMaximumSizeForEncoding.argtypes = [ctypes.c_long, ctypes.c_uint32]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        cs.DCSCopyTextDefinition.restype = ctypes.c_void_p
        cs.DCSCopyTextDefinition.argtypes = [ctypes.c_void_p, ctypes.c_void_p, _CFRange]
        return cf, cs
    except Exception:
        return None


def query_macos_system_dictionary(word: str) -> str | None:
    """安全调用 macOS 原生离线词典并保证 CFRelease 释放内存。"""
    libs = _init_macos_dcs()
    if not libs:
        return None
    cf, cs = libs
    kCFStringEncodingUTF8 = 0x08000100
    encoded = word.encode("utf-8")
    cf_word = cf.CFStringCreateWithCString(None, encoded, kCFStringEncodingUTF8)
    if not cf_word:
        return None
    cf_res = None
    try:
        cf_res = cs.DCSCopyTextDefinition(None, cf_word, _CFRange(0, len(encoded)))
        if not cf_res:
            return None
        length = cf.CFStringGetLength(cf_res)
        max_sz = cf.CFStringGetMaximumSizeForEncoding(length, kCFStringEncodingUTF8) + 1
        buf = ctypes.create_string_buffer(max_sz)
        if cf.CFStringGetCString(cf_res, buf, max_sz, kCFStringEncodingUTF8):
            return buf.value.decode("utf-8", errors="ignore").strip()
        return None
    finally:
        cf.CFRelease(cf_word)
        if cf_res:
            cf.CFRelease(cf_res)


def _generate_lemma_candidates(word: str) -> list[str]:
    w = word.lower().strip()
    candidates = [w]
    if w in IRREGULAR_LEMMAS:
        candidates.append(IRREGULAR_LEMMAS[w])
    if w.endswith("ies") and len(w) > 4:
        candidates.append(w[:-3] + "y")
    if w.endswith("es") and len(w) > 3:
        candidates.append(w[:-2])
        candidates.append(w[:-1])
    if w.endswith("s") and len(w) > 3 and not w.endswith("ss"):
        candidates.append(w[:-1])
    if w.endswith("ied") and len(w) > 4:
        candidates.append(w[:-3] + "y")
    if w.endswith("ed") and len(w) > 4:
        candidates.append(w[:-2])
        candidates.append(w[:-1])
    if w.endswith("ing") and len(w) > 5:
        candidates.append(w[:-3])
        candidates.append(w[:-3] + "e")
    if w.endswith("ly") and len(w) > 4:
        candidates.append(w[:-2])
    # 去重保序
    seen = set()
    out = []
    for c in candidates:
        if c and c not in seen:
            seen.add(c)
            out.append(c)
    return out


STOP_WORDS = {"the", "a", "an", "of", "in", "on", "at", "to", "for", "with", "by", "and", "or", "is", "are", "as", "that", "this"}


def _normalize_pos_tag(raw_pos: str) -> str:
    p = raw_pos.strip().lower().rstrip(".")
    mapping = {
        "noun": "n.",
        "n": "n.",
        "verb": "v.",
        "v": "v.",
        "transitive verb": "vt.",
        "vt": "vt.",
        "intransitive verb": "vi.",
        "vi": "vi.",
        "adjective": "adj.",
        "adj": "adj.",
        "adverb": "adv.",
        "adv": "adv.",
        "preposition": "prep.",
        "prep": "prep.",
        "conjunction": "conj.",
        "conj": "conj.",
        "pronoun": "pron.",
        "pron": "pron.",
        "phrase": "phr.",
        "phr": "phr.",
    }
    return mapping.get(p, (raw_pos.strip() + ("." if raw_pos.strip() and not raw_pos.strip().endswith(".") else "")) or "n.")


def _clean_concise_meanings(raw_chunk: str, limit: int = 4) -> str:
    """从词典释义块中剔除例句、拼音和繁杂说明，提炼简明中文义项并以分号分隔。"""
    txt = raw_chunk
    # 截断从第一个例句符号 (• / ▸) 开始的例句与长说明
    txt = re.split(r"[•▸▶]", txt)[0]
    # 清除括号内的拉丁拼音或冗长英文注释
    txt = re.sub(r"\([^)]*[A-Za-zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ][^)]*\)", " ", txt)
    txt = re.sub(r"（[^）]*）", " ", txt)
    # 按常见编号 (1) ① A. 等分割取纯中文释义片段
    txt = re.sub(r"[①②③④⑤⑥⑦⑧⑨⑩]|\(\d+\)|[A-F]\.", "；", txt)
    # 去除连续小写英文拼音与杂项拉丁标注
    txt = re.sub(r"\b[a-zA-Zāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ']{2,}\b", " ", txt)
    txt = re.sub(r"[|/&\[\]<>\"'0-9]+", " ", txt)
    segs = re.split(r"[；;，,\n]+", txt)
    cleaned: list[str] = []
    for s in segs:
        part = re.sub(r"\s+", "", s).strip()
        # 保留含中文的简洁义项（<= 14 字）
        if part and re.search(r"[\u4e00-\u9fff]", part):
            if len(part) <= 16 and part not in cleaned:
                cleaned.append(part)
            elif len(part) > 16:
                short = part[:14]
                if short not in cleaned:
                    cleaned.append(short)
        if len(cleaned) >= limit:
            break
    return "；".join(cleaned)


def _extract_concise_entries(
    raw_dcs: str | None,
    glossary_entry: dict[str, str] | None = None,
) -> tuple[str, list[dict[str, str]]]:
    """按词性换行返回简明释义条目，同一词性内多个义项用中文分号隔开。"""
    entries_by_pos: dict[str, list[str]] = {}
    phonetic = ""

    if glossary_entry:
        g_pos = _normalize_pos_tag(glossary_entry.get("pos", "") or "n.")
        g_zh = (glossary_entry.get("zh") or "").strip()
        if g_zh:
            items = [x.strip() for x in re.split(r"[；;]+", g_zh) if x.strip()]
            entries_by_pos.setdefault(g_pos, [])
            for it in items[:4]:
                if it not in entries_by_pos[g_pos]:
                    entries_by_pos[g_pos].append(it)

    if raw_dcs:
        parts = [p.strip() for p in raw_dcs.split("|") if p.strip()]
        body = raw_dcs
        if len(parts) >= 3:
            phonetic = parts[1]
            body = " ".join(parts[2:])
        elif len(parts) == 2:
            body = parts[1]

        pos_pat = re.compile(
            r"\b(transitive verb|intransitive verb|noun|verb|adjective|adverb|preposition|conjunction|pronoun|vt\.|vi\.|adj\.|adv\.|prep\.|conj\.|n\.|v\.)\b",
            re.IGNORECASE,
        )
        matches = list(pos_pat.finditer(body))
        if matches:
            for i, m in enumerate(matches):
                p_tag = _normalize_pos_tag(m.group(1))
                start = m.end()
                end = matches[i + 1].start() if i + 1 < len(matches) else len(body)
                meanings_str = _clean_concise_meanings(body[start:end], limit=4)
                if meanings_str:
                    entries_by_pos.setdefault(p_tag, [])
                    for it in meanings_str.split("；"):
                        if it and it not in entries_by_pos[p_tag] and len(entries_by_pos[p_tag]) < 4:
                            entries_by_pos[p_tag].append(it)
        else:
            meanings_str = _clean_concise_meanings(body, limit=4)
            if meanings_str:
                entries_by_pos.setdefault("n.", [])
                for it in meanings_str.split("；"):
                    if it and it not in entries_by_pos["n."]:
                        entries_by_pos["n."].append(it)

    entries = [{"pos": pos, "meaning": "；".join(items[:4])} for pos, items in entries_by_pos.items() if items]
    return phonetic, entries


def _lookup_single_token(token: str, glossary: dict[str, dict[str, str]]) -> dict[str, Any] | None:
    clean = re.sub(r"^[^A-Za-z\-]+|[^A-Za-z\-]+$", "", token.strip())
    if not clean:
        return None
    candidates = _generate_lemma_candidates(clean)
    for cand in candidates:
        if cand in glossary:
            entry = glossary[cand]
            sys_raw = query_macos_system_dictionary(cand)
            dcs_phonetic, entries = _extract_concise_entries(sys_raw, entry)
            phonetic = entry.get("phonetic") or dcs_phonetic
            first = entries[0] if entries else {"pos": entry.get("pos", ""), "meaning": entry["zh"]}
            return {
                "word": clean,
                "lemma": cand,
                "found": True,
                "phonetic": phonetic,
                "pos": first["pos"],
                "meaning": first["meaning"],
                "entries": entries,
                "source": "academic+macos" if sys_raw else "academic",
            }
    for cand in candidates:
        sys_raw = query_macos_system_dictionary(cand)
        if sys_raw:
            phonetic, entries = _extract_concise_entries(sys_raw, None)
            if entries:
                return {
                    "word": clean,
                    "lemma": cand,
                    "found": True,
                    "phonetic": phonetic,
                    "pos": entries[0]["pos"],
                    "meaning": entries[0]["meaning"],
                    "entries": entries,
                    "source": "macos_dcs",
                }
    return None


def lookup_offline_word(word: str) -> dict[str, Any]:
    raw_clean = re.sub(r"\s+", " ", word.strip())
    clean = re.sub(r"^[^A-Za-z0-9\-]+|[^A-Za-z0-9\-]+$", "", raw_clean)
    if not clean:
        return {"word": word, "found": False, "phonetic": "", "pos": "", "meaning": "未识别有效英文词句", "entries": [], "source": "none"}

    glossary = _load_academic_glossary()
    low_phrase = clean.lower()

    # 1. 多词学术短语 / 连字符词直接查学术词库与 macOS 系统短语词典
    if low_phrase in glossary:
        entry = glossary[low_phrase]
        _, entries = _extract_concise_entries(None, entry)
        return {
            "word": clean,
            "lemma": low_phrase,
            "found": True,
            "phonetic": entry.get("phonetic", ""),
            "pos": entries[0]["pos"] if entries else entry.get("pos", "phr."),
            "meaning": entries[0]["meaning"] if entries else entry["zh"],
            "entries": entries,
            "source": "academic",
        }

    # 若是词组（含空格）先尝试整串查 macOS 系统词典
    if " " in clean:
        sys_phrase = query_macos_system_dictionary(low_phrase)
        if sys_phrase:
            phonetic, entries = _extract_concise_entries(sys_phrase, None)
            if entries:
                return {
                    "word": clean,
                    "lemma": low_phrase,
                    "found": True,
                    "phonetic": phonetic,
                    "pos": entries[0]["pos"] or "phr.",
                    "meaning": entries[0]["meaning"],
                    "entries": entries,
                    "source": "macos_dcs",
                }
        # 若整串未命中系统短语，逐个核心实词组合离线释义
        tokens = [t for t in re.split(r"[\s]+", clean) if re.search(r"[A-Za-z]{2,}", t)]
        content_tokens = [t for t in tokens if t.lower() not in STOP_WORDS][:4] or tokens[:3]
        parts_items = []
        for tk in content_tokens:
            hit = _lookup_single_token(tk, glossary)
            if hit:
                parts_items.append(
                    {
                        "word": hit["word"],
                        "phonetic": hit["phonetic"],
                        "pos": hit["pos"],
                        "meaning": hit["meaning"],
                        "entries": hit.get("entries", []),
                    }
                )
        if parts_items:
            summary_line = "；".join(f"{it['word']}: {it['meaning'].split('；')[0]}" for it in parts_items)
            return {
                "word": clean,
                "lemma": low_phrase,
                "found": True,
                "phonetic": "",
                "pos": "词组拆解",
                "meaning": summary_line,
                "entries": [],
                "parts": parts_items,
                "source": "offline_phrase_parts",
            }
        return {
            "word": clean,
            "lemma": low_phrase,
            "found": False,
            "phonetic": "",
            "pos": "",
            "meaning": "离线词典未收录该词组，可点击「翻译」解析",
            "entries": [],
            "source": "none",
        }

    # 2. 单词查询
    single_hit = _lookup_single_token(clean, glossary)
    if single_hit:
        return single_hit

    cands = _generate_lemma_candidates(clean)
    return {
        "word": clean,
        "lemma": cands[-1] if cands else clean.lower(),
        "found": False,
        "phonetic": "",
        "pos": "",
        "meaning": "离线词库未收录该词，可点击「翻译」或「问 AI」",
        "entries": [],
        "source": "none",
    }


@router.get("/dictionary")
def query_dictionary(word: str = Query(..., min_length=1)) -> dict[str, Any]:
    return lookup_offline_word(word)
