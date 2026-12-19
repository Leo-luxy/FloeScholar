"""学术感知分句器与词级包围盒行级聚合工具。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

# 常见英文学术缩写（末尾带点但不作为句子结束符）
ABBREVIATIONS = {
    "al.", "fig.", "figs.", "eq.", "eqs.", "sec.", "secs.", "tab.", "tabs.",
    "ref.", "refs.", "vol.", "no.", "nos.", "pp.", "p.", "ed.", "eds.",
    "dr.", "prof.", "mr.", "mrs.", "ms.", "inc.", "ltd.", "corp.", "co.",
    "dept.", "univ.", "est.", "approx.", "vs.", "etc.", "cf.", "e.g.", "i.e.",
    "viz.", "resp.", "jan.", "feb.", "mar.", "apr.", "aug.", "sept.", "sep.",
    "oct.", "nov.", "dec.", "ch.", "chap.", "app.", "thm.", "lem.", "prop.",
    "cor.", "def.", "alg.", "proc.", "conf.", "trans.", "jour.", "lett.",
}

# 连字符合并时保留原义的常见复合词前缀/词干，其余跨行连字符直接拼接
KEEP_HYPHEN_PREFIXES = {
    "self", "multi", "non", "pre", "post", "sub", "inter", "cross", "end",
    "encoder", "decoder", "well", "high", "low", "long", "short", "real",
    "large", "small", "open", "fine", "zero", "few", "one", "two", "three",
    "left", "right", "top", "bottom", "full", "half", "so", "state", "feed",
    "dot", "scaled", "attention", "sequence", "position", "layer", "step",
}


@dataclass
class WordToken:
    """带归一化页面坐标的词单元。"""

    text: str
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    line_id: tuple[int, int, int]  # (page, block_no, line_no)
    extra_rects: list[dict[str, Any]] | None = None

    def to_rects(self) -> list[dict[str, Any]]:
        rects = [
            {
                "page": self.page,
                "x": round(max(0.0, min(1.0, self.x0)), 5),
                "y": round(max(0.0, min(1.0, self.y0)), 5),
                "w": round(max(0.001, min(1.0, self.x1 - self.x0)), 5),
                "h": round(max(0.001, min(1.0, self.y1 - self.y0)), 5),
            }
        ]
        if self.extra_rects:
            rects.extend(self.extra_rects)
        return rects


def merge_hyphenated_tokens(tokens: list[WordToken]) -> list[WordToken]:
    """合并行尾断词连字符（例如 trans- + duction -> transduction），同时保留两端坐标框。"""
    if not tokens:
        return []
    merged: list[WordToken] = []
    i = 0
    while i < len(tokens):
        cur = tokens[i]
        if (
            i + 1 < len(tokens)
            and cur.text.endswith("-")
            and len(cur.text) >= 3
            and cur.text[:-1].isalpha()
            and cur.line_id != tokens[i + 1].line_id
        ):
            nxt = tokens[i + 1]
            nxt_clean = nxt.text.lstrip("([\"'")
            if nxt_clean and nxt_clean[0].islower():
                stem = cur.text[:-1].lower()
                join_char = "-" if stem in KEEP_HYPHEN_PREFIXES else ""
                combined_text = f"{cur.text[:-1]}{join_char}{nxt.text}"
                combined_token = WordToken(
                    text=combined_text,
                    page=cur.page,
                    x0=cur.x0,
                    y0=cur.y0,
                    x1=cur.x1,
                    y1=cur.y1,
                    line_id=cur.line_id,
                    extra_rects=(cur.extra_rects or []) + nxt.to_rects(),
                )
                merged.append(combined_token)
                i += 2
                continue
        merged.append(cur)
        i += 1
    return merged


def _strip_trailing_closers(word: str) -> str:
    return word.rstrip("\"'”’)]}*†‡§")


def _is_sentence_boundary(tokens: list[WordToken], idx: int) -> bool:
    """判断 tokens[idx] 是否为学术语境下的句子结束位置。"""
    raw = tokens[idx].text
    stripped = _strip_trailing_closers(raw)
    if not stripped:
        return False

    # 必须以句子终结符结尾
    if stripped[-1] not in ".?!。？！":
        # 也检查如 `sentence.[12]` 或 `sentence.[1, 2]` 的引用后缀形式
        if not re.search(r"[.?!]\[[\d,\s\-–]+\]$", raw):
            return False

    lower = stripped.lower()
    if lower in ABBREVIATIONS:
        return False

    # 保护单个大写字母缩写（如 "A." 或 "J."）及类似 "U.S." / "Ph.D."
    if re.fullmatch(r"(?:[A-Za-z]\.)+", stripped):
        return False

    # 保护纯数字或章节编号（如 "1.", "3.2."）后紧跟标题词或非句末情况
    if re.fullmatch(r"\d+(?:\.\d+)*\.", stripped):
        return False

    # 检查下一个词的特征
    if idx + 1 >= len(tokens):
        return True

    nxt_raw = tokens[idx + 1].text
    nxt_clean = nxt_raw.lstrip("\"'“‘([")

    # 常见情况：前一个词是 `et`，当前词是 `al.`
    if idx >= 1 and tokens[idx - 1].text.lower() == "et" and lower == "al.":
        return False

    # 若后续词以小写字母开头（且不是公式/引用标记），通常不是句末
    if nxt_clean and nxt_clean[0].islower():
        # 例如 `Fig. 1 shows` 中的 `1` 不会走到这里，但 `e.g. attention` 会被拦住
        return False

    # 保护类似 `Fig. 1.` 后紧跟 `The` 或 `Table 2.` 在段中出现？不，Table 2. 后接大写往往是标题或新句
    # 但 `Eq. (1)` 不会以句点结束；若遇到 `Eq. (1).` 则是句末
    return True


def aggregate_rects(tokens: list[WordToken]) -> list[dict[str, Any]]:
    """把同一句子内的词框按水平行连续聚合（基于真实词间距而非中线切割，避免单栏句被劈成两半）。"""
    all_rects: list[dict[str, Any]] = []
    for tok in tokens:
        all_rects.extend(tok.to_rects())
    if not all_rects:
        return []

    # 按页面分组，内部按垂直中线聚为若干水平行
    by_page: dict[int, list[dict[str, Any]]] = {}
    for r in all_rects:
        by_page.setdefault(int(r["page"]), []).append(r)

    merged_rects: list[dict[str, Any]] = []
    for p_num in sorted(by_page.keys()):
        p_rects = sorted(by_page[p_num], key=lambda r: (round(r["y"], 3), r["x"]))
        lines: list[list[dict[str, Any]]] = []
        for r in p_rects:
            r_cy = r["y"] + r["h"] * 0.5
            placed = False
            for ln in lines:
                ref = ln[0]
                ref_cy = ref["y"] + ref["h"] * 0.5
                tol = max(0.006, max(r["h"], ref["h"]) * 0.55)
                if abs(r_cy - ref_cy) <= tol:
                    ln.append(r)
                    placed = True
                    break
            if not placed:
                lines.append([r])

        for ln in lines:
            ln.sort(key=lambda r: r["x"])
            # 同一水平行内，仅当横向间隔 < 0.038（远大于普通词距，小于双栏栏间距）才合并为连续框
            cur = dict(ln[0])
            for nxt in ln[1:]:
                cur_x1 = cur["x"] + cur["w"]
                nxt_x1 = nxt["x"] + nxt["w"]
                gap = nxt["x"] - cur_x1
                if gap <= 0.038:
                    new_x0 = min(cur["x"], nxt["x"])
                    new_y0 = min(cur["y"], nxt["y"])
                    new_x1 = max(cur_x1, nxt_x1)
                    new_y1 = max(cur["y"] + cur["h"], nxt["y"] + nxt["h"])
                    cur = {
                        "page": p_num,
                        "x": round(new_x0, 5),
                        "y": round(new_y0, 5),
                        "w": round(max(0.002, new_x1 - new_x0), 5),
                        "h": round(max(0.004, new_y1 - new_y0), 5),
                    }
                else:
                    merged_rects.append(cur)
                    cur = dict(nxt)
            merged_rects.append(cur)
    return merged_rects


def split_tokens_into_sentences(tokens: list[WordToken]) -> list[dict[str, Any]]:
    """将 WordToken 序列切分为精确的句子列表，每句附带 text_en 与归一化 rects。"""
    clean_tokens = merge_hyphenated_tokens(tokens)
    if not clean_tokens:
        return []

    sentences: list[dict[str, Any]] = []
    current: list[WordToken] = []

    for idx, tok in enumerate(clean_tokens):
        current.append(tok)
        if _is_sentence_boundary(clean_tokens, idx):
            text = _join_tokens_text(current)
            if text:
                sentences.append(
                    {
                        "text_en": text,
                        "rects": aggregate_rects(current),
                    }
                )
            current = []

    if current:
        text = _join_tokens_text(current)
        if text:
            sentences.append(
                {
                    "text_en": text,
                    "rects": aggregate_rects(current),
                }
            )

    return sentences


def split_plain_text_into_sentences(text: str) -> list[str]:
    """针对纯文本（无词级坐标，如 HTML 提取或手动编辑后重建句子）做学术感知分句。"""
    raw_words = text.strip().split()
    if not raw_words:
        return []
    fake_tokens = [
        WordToken(text=w, page=1, x0=0.0, y0=0.0, x1=0.1, y1=0.02, line_id=(1, 0, 0))
        for w in raw_words
    ]
    return [s["text_en"] for s in split_tokens_into_sentences(fake_tokens)]


def _join_tokens_text(tokens: list[WordToken]) -> str:
    raw = " ".join(t.text for t in tokens)
    raw = re.sub(r"\s+", " ", raw).strip()
    return raw
