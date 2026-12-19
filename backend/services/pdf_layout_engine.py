"""PyMuPDF 本地学术 PDF 双栏版面推断引擎。

核心职责：
1. 生成第 1 页高分屏封面缩略图；
2. 过滤重复页眉/页脚/页码与侧边旋转 arXiv 水印；
3. 检测图片与矢量架构图簇，合并相邻子图避免被中间劈裂，并裁剪高清 PNG；
4. 提取纯文本学术表格二维结构（供逐格翻译）；
5. 按 XY-Cut 双栏/通栏阅读序恢复段落、标题、独立公式与编号；
6. 跨栏/跨页断句自动合并与连字符拼接；
7. 识别 References 参考文献区并自动标记跳过翻译；
8. 为每段生成精确到句子级的多页/多行归一化 `rects_json`。
"""

from __future__ import annotations

import io
import json
import os
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF

from .sentence_splitter import WordToken, split_tokens_into_sentences

SECTION_HEADING_RE = re.compile(
    r"^(?:"
    r"(?P<num>(?:(?:[1-9]|1\d|20)(?:\.\d+)*\.?)|(?:[IVX]+\.)|(?:[A-Z]\.\d+(?:\.\d+)*\.?))\s+"
    r"(?P<title>[A-Z][A-Za-z0-9\-\–\—:/,&()'’\s]{1,90})"
    r"|"
    r"(?P<named>Abstract|Introduction|Background|Related Work|Methodology|Method|Methods|"
    r"Approach|Model Architecture|Experiments|Experimental Setup|Results|Evaluation|"
    r"Discussion|Limitations|Conclusion|Conclusions|Acknowledgements?|References|Bibliography|Appendix(?:\s+[A-Z0-9]+)?)"
    r")$"
)

# 中文一级/二级章节与标准学术栏目正则
CN_L1_SECTION_RE = re.compile(
    r"^(?:"
    r"(?P<cn_num>[一二三四五六七八九十]+)\s*[、.]\s*(?P<cn_title>.{1,34})"
    r"|"
    r"(?P<part_num>第[一二三四五六七八九十\d]+[章节部分])\s*[:：、.\s]\s*(?P<part_title>.{1,34})"
    r"|"
    r"(?P<num0>(?:0(?![.\d])|[1-9]\d?(?:\.\d+)*))\s+(?P<zh_title>[\u4e00-\u9fff][^\n]{1,36})"
    r"|"
    r"(?P<zh_named>摘\s*要|引\s*言|前\s*言|绪\s*论|文献综述|研究设计|实证结果|稳健性检验|稳健性分析|结\s*论|结论与建议|结\s*语|结束语|参考文献|附\s*录(?:\s*[A-Z0-9\u4e00-\u9fff]+)?|致\s*谢)"
    r")$"
)

CN_L2_SECTION_RE = re.compile(
    r"^(?P<sub_num>[（(][一二三四五六七八九十]{1,3}[）)])\s*(?P<sub_title>[\u4e00-\u9fffA-Za-z][^\n]{1,36})$"
)

CAPTION_RE = re.compile(r"^(Figure|Fig\.|Table|Tab\.|Algorithm)\s*\d+[:.\s]", re.IGNORECASE)
EQUATION_NUM_RE = re.compile(r"\((\d+(?:\.\d+)?)\)\s*$")
FOOTNOTE_RE = re.compile(r"^[\*†‡§\d]{1,2}\s+[A-Za-z]")


@dataclass
class RawTextBlock:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    tokens: list[WordToken]
    avg_size: float
    is_bold: bool
    column_index: int = 0  # 0=左栏或通栏, 1=右栏
    is_full_width: bool = False
    block_type: str = "paragraph"
    number_label: str = ""
    level: int = 0


@dataclass
class ParsedDocument:
    title: str
    authors: list[str]
    abstract: str
    arxiv_id: str
    doi: str
    page_count: int
    sections: list[dict[str, Any]] = field(default_factory=list)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    sentences: list[dict[str, Any]] = field(default_factory=list)


def _rect_iou_or_overlap(a: tuple[float, float, float, float], b: tuple[float, float, float, float], margin: float = 0.0) -> bool:
    ax0, ay0, ax1, ay1 = a[0] - margin, a[1] - margin, a[2] + margin, a[3] + margin
    bx0, by0, bx1, by1 = b
    return not (ax1 < bx0 or bx1 < ax0 or ay1 < by0 or by1 < ay0)


def _merge_boxes(boxes: list[tuple[float, float, float, float]], pad_x: float, pad_y: float) -> list[tuple[float, float, float, float]]:
    """通过膨胀连通域合并同一张复杂矢量图或左右并排子图，防止横跨宽图被切开。"""
    if not boxes:
        return []
    clusters = list(boxes)
    changed = True
    while changed:
        changed = False
        new_clusters: list[tuple[float, float, float, float]] = []
        used = [False] * len(clusters)
        for i in range(len(clusters)):
            if used[i]:
                continue
            cur = clusters[i]
            used[i] = True
            for j in range(i + 1, len(clusters)):
                if used[j]:
                    continue
                other = clusters[j]
                # 同水平带且间距较小，或直接相交
                expanded = (cur[0] - pad_x, cur[1] - pad_y, cur[2] + pad_x, cur[3] + pad_y)
                if _rect_iou_or_overlap(expanded, other):
                    cur = (
                        min(cur[0], other[0]),
                        min(cur[1], other[1]),
                        max(cur[2], other[2]),
                        max(cur[3], other[3]),
                    )
                    used[j] = True
                    changed = True
            new_clusters.append(cur)
        clusters = new_clusters
    return clusters


def _extract_figure_regions(page: fitz.Page) -> list[tuple[float, float, float, float]]:
    """提取当前页的插图与矢量架构图区域（返回绝对页面坐标列表）。"""
    pw, ph = page.rect.width, page.rect.height
    candidates: list[tuple[float, float, float, float]] = []

    page_box = fitz.Rect(page.rect)

    # 1. 位图 XObject 区域（必须与页面画布求交，严防页外负坐标触发零宽 Pixmap）
    for img_info in page.get_images(full=True):
        xref = img_info[0]
        for rect in page.get_image_rects(xref):
            clipped = fitz.Rect(rect) & page_box
            if clipped.is_empty or clipped.is_infinite:
                continue
            if clipped.width > 24 and clipped.height > 24 and clipped.width < pw * 0.96 and clipped.height < ph * 0.88:
                candidates.append((clipped.x0, clipped.y0, clipped.x1, clipped.y1))

    # 2. 矢量图聚类（架构图/流程图常由大量矩形与连线构成）
    drawings = page.get_drawings()
    vector_boxes: list[tuple[float, float, float, float]] = []
    for d in drawings:
        raw_r = d.get("rect")
        if raw_r is None:
            continue
        r = fitz.Rect(raw_r) & page_box
        if r.is_empty or r.is_infinite:
            continue
        # 过滤整页背景边框和细小水平横线（比如页眉线、表格三线）
        if r.width > pw * 0.92 and r.height > ph * 0.92:
            continue
        if r.height <= 2.5 and r.width > 20:
            continue
        if r.width <= 2.5 and r.height > 20:
            continue
        if r.width * r.height > 16:
            vector_boxes.append((r.x0, r.y0, r.x1, r.y1))

    if len(vector_boxes) >= 6:
        merged_vec = _merge_boxes(vector_boxes, pad_x=pw * 0.04, pad_y=14.0)
        for box in merged_vec:
            bw, bh = box[2] - box[0], box[3] - box[1]
            # 只保留真正像图表的较大矢量集群，避免把带框文本框或公式框误认为插图
            if bw > pw * 0.18 and bh > 52 and bh < ph * 0.82:
                candidates.append(box)

    # 合并重叠/紧邻的图片与矢量标注区域（保留横跨宽图完整性），并夹紧至当前页可视画布内
    final_boxes = _merge_boxes(candidates, pad_x=pw * 0.06, pad_y=14.0)
    clamped: list[tuple[float, float, float, float]] = []
    for b in final_boxes:
        cx0 = max(page_box.x0, b[0])
        cy0 = max(page_box.y0, b[1])
        cx1 = min(page_box.x1, b[2])
        cy1 = min(page_box.y1, b[3])
        if (cx1 - cx0) > 36 and (cy1 - cy0) > 36:
            clamped.append((cx0, cy0, cx1, cy1))
    return clamped


def _extract_tables(page: fitz.Page, figure_boxes: list[tuple[float, float, float, float]]) -> list[dict[str, Any]]:
    """调用 PyMuPDF find_tables 提取纯文本表格二维数组。"""
    tables_out: list[dict[str, Any]] = []
    try:
        finder = page.find_tables()
        tables = finder.tables if finder else []
    except Exception:
        return []

    pw, ph = page.rect.width, page.rect.height
    for idx, tab in enumerate(tables):
        bbox = tuple(tab.bbox)
        bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
        if bw < pw * 0.18 or bh < 24:
            continue
        # 避免与插图区域重复
        if any(_rect_iou_or_overlap(bbox, fb, margin=-4.0) for fb in figure_boxes):
            continue
        try:
            raw_rows = tab.extract()
        except Exception:
            continue
        if not raw_rows or len(raw_rows) < 2:
            continue
        # 至少包含有效文字单元格，且列数 >= 2
        clean_rows: list[list[str]] = []
        non_empty_cells = 0
        for row in raw_rows:
            c_row = [re.sub(r"\s+", " ", (cell or "")).strip() for cell in row]
            non_empty_cells += sum(1 for c in c_row if c)
            clean_rows.append(c_row)
        if non_empty_cells < 4 or max(len(r) for r in clean_rows) < 2:
            continue
        tables_out.append(
            {
                "bbox_abs": bbox,
                "bbox": [round(bbox[0] / pw, 5), round(bbox[1] / ph, 5), round(bbox[2] / pw, 5), round(bbox[3] / ph, 5)],
                "rows_en": clean_rows,
                "rows_zh": [list(r) for r in clean_rows],
            }
        )
    return tables_out


def _normalize_unicode_math(text: str) -> str:
    """将常见数学 Unicode 字符转为易读文本或 LaTeX。"""
    replacements = {
        "√": r"\sqrt{",
        "∑": r"\sum ",
        "∏": r"\prod ",
        "∫": r"\int ",
        "∞": r"\infty ",
        "≤": r"\le ",
        "≥": r"\ge ",
        "≠": r"\neq ",
        "≈": r"\approx ",
        "×": r"\times ",
        "·": r"\cdot ",
        "∈": r"\in ",
        "→": r"\rightarrow ",
        "α": r"\alpha ",
        "β": r"\beta ",
        "γ": r"\gamma ",
        "δ": r"\delta ",
        "ε": r"\epsilon ",
        "θ": r"\theta ",
        "λ": r"\lambda ",
        "μ": r"\mu ",
        "σ": r"\sigma ",
        "τ": r"\tau ",
        "ϕ": r"\phi ",
        "φ": r"\varphi ",
        "ω": r"\omega ",
    }
    res = text
    for k, v in replacements.items():
        res = res.replace(k, v)
    return res


def _looks_like_equation(text: str, box_w_norm: float, x_center_norm: float, avg_size: float, body_size: float) -> bool:
    s = text.strip()
    if not s or len(s) > 220:
        return False
    # 末尾带 (1) 或 (12) 公式编号且中间出现 = 或数学算符
    if EQUATION_NUM_RE.search(s) and ("=" in s or "softmax" in s.lower() or "attention" in s.lower() or "∑" in s or "∈" in s):
        return True
    # 居中短数学表达式
    if 0.30 < x_center_norm < 0.70 and box_w_norm < 0.45:
        math_ops = sum(s.count(ch) for ch in "=+-*/∑∏∫√≤≥≈∈()[]{}")
        if math_ops >= 3 and "=" in s and not s.endswith("."):
            return True
    return False


def _is_bold_font(font_name: str, flags: int = 0) -> bool:
    if flags & 16:
        return True
    fl = (font_name or "").lower()
    return (
        "bold" in fl
        or "black" in fl
        or "heavy" in fl
        or fl.endswith(".b")
        or ".b+" in fl
        or "-b" in fl
        or fl.endswith("b") and "+" in fl and fl.split("+")[-1].startswith("adv")
    )


def _is_rotated_line_dir(dir_vec: tuple[float, float] | list[float] | None) -> bool:
    """识别斜向水印（如 45° 对角刊名水印）或竖向旋转边栏文字。"""
    if not dir_vec or len(dir_vec) < 2:
        return False
    dx, dy = float(dir_vec[0]), float(dir_vec[1])
    return abs(dy) > 0.18 or abs(dx) < 0.85


def _detect_repeated_headers_footers(pages_blocks: list[list[dict[str, Any]]], page_heights: list[float]) -> set[str]:
    """检测在多页顶部/底部重复出现的页眉页脚文本及跨页重复短水印以供静默过滤。"""
    if len(pages_blocks) < 2:
        return set()
    edge_counter: Counter[str] = Counter()
    anywhere_short_counter: Counter[str] = Counter()
    for p_idx, blocks in enumerate(pages_blocks):
        ph = page_heights[p_idx] or 1.0
        seen_edge: set[str] = set()
        seen_short: set[str] = set()
        for b in blocks:
            if b.get("type", 0) != 0:
                continue
            txt = " ".join(
                sp["text"]
                for ln in b.get("lines", [])
                if not _is_rotated_line_dir(ln.get("dir"))
                for sp in ln.get("spans", [])
            ).strip()
            if not txt:
                continue
            norm = _normalize_frontmatter_line(re.sub(r"\d+", "#", txt)).strip()
            y0, y1 = b["bbox"][1] / ph, b["bbox"][3] / ph
            if (y0 < 0.115 or y1 > 0.895) and norm and len(norm) <= 95:
                seen_edge.add(norm)
            if len(norm) <= 32:
                seen_short.add(norm)
        for item in seen_edge:
            edge_counter[item] += 1
        for item in seen_short:
            anywhere_short_counter[item] += 1
    edge_threshold = max(2, len(pages_blocks) // 4)
    out = {k for k, v in edge_counter.items() if v >= edge_threshold}
    short_threshold = max(3, len(pages_blocks) // 2)
    out.update(k for k, v in anywhere_short_counter.items() if v >= short_threshold)
    return out


def _split_tokens_by_paragraphs(
    tokens: list[WordToken], block_x0: float, block_x1: float
) -> list[list[WordToken]]:
    """若单个 PyMuPDF 块内部包含多个缩进段落或大行距间隔，将其拆分为独立逻辑自然段。"""
    if not tokens:
        return []
    lines: list[list[WordToken]] = []
    cur_line: list[WordToken] = [tokens[0]]
    for tok in tokens[1:]:
        if tok.line_id == cur_line[-1].line_id or abs(tok.y0 - cur_line[-1].y0) < 0.004:
            cur_line.append(tok)
        else:
            lines.append(cur_line)
            cur_line = [tok]
    lines.append(cur_line)

    if len(lines) <= 1:
        return [tokens]

    # 估算常规行高步长
    steps = [
        lines[i + 1][0].y0 - lines[i][0].y0
        for i in range(len(lines) - 1)
        if 0.005 < (lines[i + 1][0].y0 - lines[i][0].y0) < 0.04
    ]
    typical_step = sorted(steps)[len(steps) // 2] if steps else 0.015

    chunks: list[list[WordToken]] = []
    cur_chunk: list[WordToken] = list(lines[0])

    for i in range(1, len(lines)):
        prev_ln = lines[i - 1]
        cur_ln = lines[i]
        prev_end_x = max(t.x1 for t in prev_ln)
        prev_last_txt = prev_ln[-1].text.strip()
        cur_start_x = min(t.x0 for t in cur_ln)
        dy = cur_ln[0].y0 - prev_ln[0].y0

        big_gap = dy > typical_step * 1.48
        short_prev_line = prev_end_x < block_x1 - 0.045 and bool(prev_last_txt) and prev_last_txt[-1] in ".?!。？！"
        indented_next = cur_start_x > block_x0 + 0.012
        next_line_txt = _clean_heading_display(" ".join(t.text for t in cur_ln))
        cur_chunk_txt = _clean_heading_display(" ".join(t.text for t in cur_chunk))

        def _is_standalone_heading_line(s: str) -> bool:
            if not s or len(s) > 65 or s.endswith(("。", "；", ";")):
                return False
            return bool(
                SECTION_HEADING_RE.match(s)
                or CN_L1_SECTION_RE.match(s)
                or CN_L2_SECTION_RE.match(s)
                or CAPTION_RE.match(s)
            )

        next_is_heading = _is_standalone_heading_line(next_line_txt)
        prev_was_heading = (len(cur_chunk) <= 12) and _is_standalone_heading_line(cur_chunk_txt)

        if big_gap or next_is_heading or prev_was_heading or (short_prev_line and indented_next):
            chunks.append(cur_chunk)
            cur_chunk = list(cur_ln)
        else:
            cur_chunk.extend(cur_ln)

    if cur_chunk:
        chunks.append(cur_chunk)
    return chunks


def _extract_body_font_size(pages_blocks: list[list[dict[str, Any]]]) -> float:
    sizes: Counter[float] = Counter()
    for blocks in pages_blocks:
        for b in blocks:
            if b.get("type", 0) != 0:
                continue
            for ln in b.get("lines", []):
                for sp in ln.get("spans", []):
                    txt = sp.get("text", "").strip()
                    if len(txt) >= 3:
                        sizes[round(float(sp.get("size", 10.0)), 1)] += len(txt)
    if not sizes:
        return 10.0
    return sizes.most_common(1)[0][0]


def _should_merge_paragraphs(prev: RawTextBlock, cur: RawTextBlock, body_size: float) -> bool:
    """判断两个相邻文本块是否属于跨栏或跨页被截断的同一自然段。"""
    if prev.block_type != "paragraph" or cur.block_type != "paragraph":
        return False
    # 必须是同一栏接续，或是上一栏(左栏)末尾接下一栏(右栏)开头，或是上一页最后一段接下一页第一段
    same_page_cross_col = (prev.page == cur.page and prev.column_index == 0 and cur.column_index == 1)
    next_page_cont = (cur.page == prev.page + 1)
    same_col_tight = (prev.page == cur.page and prev.column_index == cur.column_index and (cur.y0 - prev.y1) < 0.032)

    if not (same_page_cross_col or next_page_cont or same_col_tight):
        return False

    prev_txt = prev.text.strip()
    cur_txt = cur.text.strip()
    if not prev_txt or not cur_txt:
        return False

    # 如果上一段以完整句子结束标点结束，除非是连字符否则不合并
    if prev_txt.endswith(("-", "–")):
        return True
    if prev_txt[-1] in ".?!。？！:":
        return False

    # 如果下一段像标题、列表项、图注、脚注，不合并
    if CAPTION_RE.match(cur_txt) or SECTION_HEADING_RE.match(cur_txt) or FOOTNOTE_RE.match(cur_txt):
        return False
    if re.match(r"^(?:\d+[.)]|[•\-*]|\[\d+\])\s+", cur_txt):
        return False

    # 如果下一段以小写字母、逗号、分号或右括号开头，必然是断句续接
    if cur_txt[0].islower() or cur_txt[0] in ",;)]":
        return True

    # 跨栏/跨页时，前段没以句末标点结束且字号一致，合并完整语义
    if (same_page_cross_col or next_page_cont) and abs(prev.avg_size - cur.avg_size) <= 1.2:
        return True

    return False


def _load_cjk_repair_fonts() -> tuple[fitz.Font, fitz.Font]:
    """加载用于修补缺失字形 PDF 的高清宋体（常规 + 粗体），跨平台回退内置 CJK 字体。"""
    songti_path = Path("/System/Library/Fonts/Supplemental/Songti.ttc")
    if songti_path.exists():
        try:
            from fontTools.ttLib import TTCollection

            ttc = TTCollection(str(songti_path))
            if len(ttc.fonts) > 6:
                b_reg = io.BytesIO()
                b_bold = io.BytesIO()
                ttc.fonts[6].save(b_reg)
                ttc.fonts[1].save(b_bold)
                return (
                    fitz.Font(fontbuffer=b_reg.getvalue()),
                    fitz.Font(fontbuffer=b_bold.getvalue()),
                )
        except Exception:
            pass
    fallback = fitz.Font(fontname="cjk")
    return fallback, fallback


def _detect_empty_glyph_fonts(doc: fitz.Document) -> set[str]:
    """检测 PDF 内嵌 TrueType 字体中所有轮廓为空（.notdef 0 轮廓）的坏字体名称。"""
    empty_fonts: set[str] = set()
    checked: set[int] = set()
    try:
        from fontTools.ttLib import TTFont
    except Exception:
        return empty_fonts

    for pno in range(len(doc)):
        for f_info in doc[pno].get_fonts():
            xref = f_info[0]
            basefont = str(f_info[3] or "")
            if xref in checked:
                continue
            checked.add(xref)
            try:
                _, ext, _, buf = doc.extract_font(xref)
                if not buf or ext != "ttf":
                    continue
                tt = TTFont(io.BytesIO(buf))
                if "glyf" not in tt:
                    continue
                gorder = tt.getGlyphOrder()
                glyf = tt["glyf"]
                if gorder and all(
                    glyf[g].numberOfContours == 0 and not glyf[g].isComposite()
                    for g in gorder
                ):
                    empty_fonts.add(basefont)
                    if "+" in basefont:
                        empty_fonts.add(basefont.split("+", 1)[1])
            except Exception:
                continue
    return empty_fonts


def repair_missing_glyph_pdf_if_needed(pdf_path: str | Path) -> bool:
    """原地修补缺失中文字形的 PDF（ToUnicode 完整但字体 glyf 轮廓全空）。

    仅在检测到 `empty_glyph` 坏字体且存在实际引用它的非空白字符时触发；
    保留原页面所有插图、矢量表格线与底纹，按原字符行/栏槽位嵌入真实宋体子集。
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        return False

    src_doc = fitz.open(str(pdf_path))
    try:
        empty_fonts = _detect_empty_glyph_fonts(src_doc)
        if not empty_fonts:
            return False

        # 先检查是否确实存在落入坏字体且有可见 Unicode 文本的字符
        has_missing_chars = False
        for page in src_doc:
            rd = page.get_text("rawdict")
            for blk in rd.get("blocks", []):
                if blk.get("type", 0) != 0:
                    continue
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        fname = str(sp.get("font") or "")
                        if fname in empty_fonts or fname.split("+", 1)[-1] in empty_fonts:
                            if any(ch.get("c", "").strip() for ch in sp.get("chars", [])):
                                has_missing_chars = True
                                break
                    if has_missing_chars:
                        break
                if has_missing_chars:
                    break
            if has_missing_chars:
                break

        if not has_missing_chars:
            return False

        f_reg, f_bold = _load_cjk_repair_fonts()
        buf_bytes = src_doc.tobytes()
    finally:
        src_doc.close()

    doc = fitz.open("pdf", buf_bytes)
    repaired_any = False
    try:
        for page in doc:
            rd = page.get_text("rawdict")
            pending_runs: list[tuple[float, float, str, float, float, int, bool]] = []

            for blk in rd.get("blocks", []):
                if blk.get("type", 0) != 0:
                    continue
                for ln in blk.get("lines", []):
                    if _is_rotated_line_dir(ln.get("dir")):
                        continue
                    spans = ln.get("spans", [])
                    bad_spans = [
                        sp for sp in spans
                        if (str(sp.get("font") or "") in empty_fonts or str(sp.get("font") or "").split("+", 1)[-1] in empty_fonts)
                    ]
                    if not bad_spans:
                        continue

                    # 只针对真正缺失字形的坏字体 span 进行 redact 与宋体填充，保留原有正常符号字形
                    line_items: list[tuple[dict[str, Any], float, int, bool]] = []
                    for sp in bad_spans:
                        sz = max(5.5, float(sp.get("size", 9.5)))
                        col = int(sp.get("color", 0))
                        is_b = bool(sp.get("flags", 0) & 16) or sz >= 12.5 or "Bold" in str(sp.get("font") or "")
                        sp_has_drawable = False
                        for ch in sp.get("chars", []):
                            c_raw = str(ch.get("c") or "")
                            if not c_raw or c_raw == "\x00":
                                continue
                            if c_raw.strip():
                                sp_has_drawable = True
                            line_items.append((ch, sz, col, is_b))
                        if sp_has_drawable:
                            r_sp = fitz.Rect(sp["bbox"])
                            # 内缩 0.35pt 防止误擦紧邻的正常字体标点/括号 span
                            if r_sp.height > 2.0 and r_sp.width > 2.0:
                                r_sp = fitz.Rect(r_sp.x0 + 0.25, r_sp.y0 + 0.25, r_sp.x1 - 0.25, r_sp.y1 - 0.25)
                            page.add_redact_annot(r_sp, fill=False)

                    if not line_items:
                        continue

                    runs: list[list[tuple[dict[str, Any], float, int, bool]]] = []
                    cur_run: list[tuple[dict[str, Any], float, int, bool]] = []
                    prev_x_end: float | None = None
                    for item in line_items:
                        ch, sz, _, _ = item
                        ox = float(ch["origin"][0])
                        if cur_run and prev_x_end is not None and (ox - prev_x_end) > sz * 1.1:
                            runs.append(cur_run)
                            cur_run = []
                        cur_run.append(item)
                        prev_x_end = max(ox + sz * 0.3, float(ch["bbox"][2]))
                    if cur_run:
                        runs.append(cur_run)

                    for run in runs:
                        non_ws = [it for it in run if str(it[0].get("c") or "").strip()]
                        if not non_ws:
                            continue
                        run_str = "".join(str(it[0].get("c") or "") for it in run).strip()
                        if not run_str:
                            continue
                        x_first = float(non_ws[0][0]["origin"][0])
                        y_base = float(non_ws[0][0]["origin"][1])
                        x_last = max(
                            float(non_ws[-1][0]["bbox"][2]),
                            float(non_ws[-1][0]["origin"][0]) + non_ws[-1][1] * 0.5,
                        )
                        avg_sz = sum(it[1] for it in non_ws) / len(non_ws)
                        avail_w = max(avg_sz * 0.5, x_last - x_first)
                        dominant_col = non_ws[0][2]
                        dominant_bold = sum(1 for it in non_ws if it[3]) > len(non_ws) * 0.5
                        pending_runs.append((x_first, y_base, run_str, avg_sz, avail_w, dominant_col, dominant_bold))

            if not pending_runs:
                continue

            page.apply_redactions(
                images=fitz.PDF_REDACT_IMAGE_NONE,
                graphics=fitz.PDF_REDACT_LINE_ART_NONE,
            )

            for x_first, y_base, run_str, sz, avail_w, col, is_b in pending_runs:
                font = f_bold if is_b else f_reg
                target_sz = sz * 0.90
                nat_w_at_1 = max(0.01, font.text_length(run_str, fontsize=1.0))
                sx = min(1.0, max(0.46, avail_w / (nat_w_at_1 * target_sz)))
                eff_fsz = target_sz * sx
                sy = 1.0 / sx
                piv = fitz.Point(x_first, y_base)
                tw = fitz.TextWriter(page.rect)
                tw.append(piv, run_str, font=font, fontsize=eff_fsz)
                r = ((col >> 16) & 255) / 255.0
                g = ((col >> 8) & 255) / 255.0
                b_c = (col & 255) / 255.0
                tw.write_text(page, color=(r, g, b_c), morph=(piv, fitz.Matrix(1.0, sy)))
            repaired_any = True

        if repaired_any:
            doc.subset_fonts()
            tmp_path = pdf_path.with_suffix(".repaired.tmp.pdf")
            doc.save(str(tmp_path), garbage=3, deflate=True)
            os.replace(tmp_path, pdf_path)
    finally:
        doc.close()

    return repaired_any


def _normalize_frontmatter_line(s: str) -> str:
    """将全角数字/字母/标点归一化为半角，清理私用区伪字符并规范中文标题空白。"""
    norm = unicodedata.normalize("NFKC", s or "")
    # 清理方正/Founder 等排版私用区符号
    norm = re.sub(r"[\ue000-\uf8ff]+", " ", norm)
    norm = re.sub(r"\s+", " ", norm).strip()
    if len(re.findall(r"[\u4e00-\u9fff]", norm)) >= max(2, len(norm) * 0.30):
        norm = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", norm)
    return norm.strip()


BAD_TITLE_EXACT = {
    "source",
    "untitled",
    "untitled paper",
    "document",
    "paper",
    "pdf",
    "fulltext",
    "download",
    "article",
    "working paper",
    "working paper series",
    "nber working paper series",
    "discussion paper series",
    "technical report",
}

JOURNAL_MASTHEAD_EXACT = {
    "金融研究",
    "经济研究",
    "管理世界",
    "管理科学学报",
    "中国工业经济",
    "会计研究",
    "世界经济",
    "中国社会科学",
    "经济学(季刊)",
    "经济学季刊",
    "数量经济技术经济研究",
    "财经研究",
    "南开管理评论",
    "系统工程理论与实践",
    "统计研究",
    "金融经济学研究",
    "经济科学",
    "证券市场导报",
    "投资研究",
    "国际金融研究",
    "中国软科学",
    "科研管理",
    "科学学研究",
    "计算机学报",
    "软件学报",
    "自动化学报",
    "Expert Systems with Applications",
    "Knowledge-Based Systems",
    "Emerging Markets Finance and Trade",
    "The Journal of Finance",
    "European Journal of Operational Research",
    "Journal of Financial Economics",
    "Journal of Econometrics",
    "Journal of Empirical Finance",
}

_JOURNAL_EN_PREFIX_RE = re.compile(
    r"^(?:Journal\s+of|Annual\s+Review\s+of|The\s+Review\s+of|Review\s+of|Proceedings\s+of|"
    r"Transactions\s+on|Quarterly\s+Journal\s+of|American\s+Economic|Econometrica|"
    r"Contents\s+lists\s+available\s+at|journal\s+homepage\s*:|"
    r"Author'?s\s+personal\s+copy|Downloaded\s+from)\b",
    re.IGNORECASE,
)


def is_journal_masthead_or_banner(text: str, y0: float = 0.5) -> bool:
    """识别中英文期刊刊头、出版商横幅与顶部栏目标签，避免误当作论文主标题。"""
    s = _normalize_frontmatter_line(text)
    if not s:
        return True
    compact = re.sub(r"[\s·•\-_:：()（）]+", "", s).lower()
    if compact in {re.sub(r"[\s·•\-_:：()（）]+", "", j).lower() for j in JOURNAL_MASTHEAD_EXACT}:
        return True
    if _JOURNAL_EN_PREFIX_RE.match(s):
        return True
    # 位于首页/页脚边缘、且无具体宾语的短期刊名（<= 8 个字）
    if (y0 < 0.16 or y0 > 0.85) and len(compact) <= 8 and re.search(r"(?:研究|学报|评论|季刊|杂志|通讯|论坛)$", compact):
        return True
    return False


def is_junk_title(title: str) -> bool:
    """判断提取/外部返回的标题是否属于 source.pdf 误解析、软件水印、刊头或无意义文件名。"""
    s = _normalize_frontmatter_line(title)
    if len(s) < 4:
        return True
    low = s.lower()
    if low in BAD_TITLE_EXACT:
        return True
    if is_journal_masthead_or_banner(s, y0=0.05):
        return True
    if low.endswith((".pdf", ".docx", ".doc", ".tex", ".caj")):
        return True
    if low.startswith(("microsoft word", "wps ", "adobe acrobat", "cnki", "arxiv:")):
        return True
    if re.fullmatch(r"[\d\W_]{4,}", s) or re.fullmatch(r"[0-9a-f]{12,}", low):
        return True
    return False


_NOISE_TOP_LINE_RE = re.compile(
    r"^(?:arXiv:|DOI:|https?://|http://|ISSN|CN\s*\d+|Vol\.|No\.|第\s*\d+\s*卷|总第|\(?总第|\d{4}\s*年第\s*\d+\s*期|"
    r"Received|Accepted|Published|Available online|www\.|©|\(cid:|ScienceDirect|Elsevier|Springer|"
    r"NBER\s+WORKING\s+PAPER|WORKING\s+PAPER\s+SERIES|SSRN\s+Electronic|Working\s+Paper\s+\d+|"
    r"中国知网|CNKI|文章编号|中图分类号|文献标志码|基金项目|收稿日期|作者简介|General\s*No|"
    r"[\*∗☆†‡§①②③④⑤⑥]+本文感谢)",
    re.IGNORECASE,
)

_SUPERSCRIPT_MARKER_RE = re.compile(r"^[\s①②③④⑤⑥⑦⑧⑨⑩*∗☆†‡§\d,，、]+$")
_SUBTITLE_LEAD_RE = re.compile(r"^(?:——+|—{2,}|—|:|：)")
_FOOTNOTE_META_LINE_RE = re.compile(r"^(?:收稿日期|作者简介|基金项目|[\*∗☆†‡§①②③④]\s*本文感谢|JEL\s*分类|中图分类号|文献标志码)")


def _strip_title_edge_markers(text: str) -> str:
    s = re.sub(r"^[①②③④⑤⑥*∗☆†‡§]+\s*", "", text or "")
    s = re.sub(r"\s*[①②③④⑤⑥*∗☆†‡§]+$", "", s)
    return re.sub(r"\s+", " ", s).strip()


def extract_pdf_frontmatter(pdf_path: str | Path, original_filename: str = "") -> dict[str, Any]:
    """按视觉阅读序精准抽取 PDF 首页主副标题、关键词、摘要、年份、DOI、arXiv ID 与首页正文摘录。"""
    pdf_path = Path(pdf_path)
    doc = fitz.open(str(pdf_path))
    try:
        page_count = len(doc)
        if page_count == 0:
            return {"title": "", "arxiv_id": "", "doi": "", "keywords": [], "abstract": "", "year": None, "frontmatter_text": ""}

        line_entries: list[dict[str, Any]] = []
        all_sizes: list[float] = []
        ordered_page_texts: list[str] = []

        scan_pages = min(page_count, 2)
        for p_idx in range(scan_pages):
            page = doc[p_idx]
            pw = float(page.rect.width) or 1.0
            ph = float(page.rect.height) or 1.0
            page_lines: list[dict[str, Any]] = []
            d = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE)
            for blk in d.get("blocks", []):
                if blk.get("type", 0) != 0:
                    continue
                for ln in blk.get("lines", []):
                    # 忽略旋转侧边水印
                    dir_vec = ln.get("dir", (1, 0))
                    if abs(dir_vec[0]) < 0.5:
                        continue
                    lx0, ly0, lx1, ly1 = ln["bbox"]
                    nx0, ny0, nx1, ny1 = lx0 / pw, ly0 / ph, lx1 / pw, ly1 / ph
                    spans = ln.get("spans", [])
                    texts: list[str] = []
                    weighted_sz = 0.0
                    char_cnt = 0
                    bold_cnt = 0
                    for sp in spans:
                        t = sp.get("text", "")
                        st = t.strip()
                        if not st:
                            if texts:
                                texts.append(" ")
                            continue
                        texts.append(t)
                        cl = len(st)
                        char_cnt += cl
                        sz = float(sp.get("size", 10.0))
                        weighted_sz += sz * cl
                        all_sizes.append(sz)
                        if (sp.get("flags", 0) & 16) or "bold" in str(sp.get("font", "")).lower():
                            bold_cnt += cl
                    txt = _normalize_frontmatter_line("".join(texts))
                    if not txt or char_cnt == 0:
                        continue
                    entry = {
                        "page": p_idx,
                        "text": txt,
                        "x0": nx0,
                        "y0": ny0,
                        "x1": nx1,
                        "y1": ny1,
                        "size": weighted_sz / max(1, char_cnt),
                        "is_bold": (bold_cnt / max(1, char_cnt)) > 0.5,
                    }
                    page_lines.append(entry)

            # 按视觉纵坐标排序，并合并同一基线上因老式 LaTeX 字距拆分的水平碎片（如 LONG / SHOR / T-TERM / MEMOR / Y）
            page_lines.sort(key=lambda item: (round(item["y0"], 3), round(item["x0"], 3)))
            merged_page_lines: list[dict[str, Any]] = []
            for cur in page_lines:
                if merged_page_lines:
                    prev = merged_page_lines[-1]
                    dx = cur["x0"] - prev["x1"]
                    same_band = (
                        abs(cur["y0"] - prev["y0"]) <= 0.004
                        and abs(cur["y1"] - prev["y1"]) <= 0.008
                        and -0.012 <= dx <= 0.045
                        and abs(cur["size"] - prev["size"]) <= max(0.5, prev["size"] * 0.25)
                    )
                    if same_band:
                        sep = "" if dx <= 0.003 else " "
                        prev["text"] = _normalize_frontmatter_line(f"{prev['text']}{sep}{cur['text']}")
                        prev["x0"] = min(prev["x0"], cur["x0"])
                        prev["y0"] = min(prev["y0"], cur["y0"])
                        prev["x1"] = max(prev["x1"], cur["x1"])
                        prev["y1"] = max(prev["y1"], cur["y1"])
                        prev["size"] = max(prev["size"], cur["size"])
                        prev["is_bold"] = prev["is_bold"] or cur["is_bold"]
                        continue
                merged_page_lines.append(dict(cur))

            line_entries.extend(merged_page_lines)
            main_lines = [
                ln["text"]
                for ln in merged_page_lines
                if ln["y0"] <= 0.88 and not _FOOTNOTE_META_LINE_RE.match(ln["text"])
            ]
            meta_lines = [
                ln["text"]
                for ln in merged_page_lines
                if ln["text"] not in main_lines and not _SUPERSCRIPT_MARKER_RE.match(ln["text"])
            ]
            ordered_page_texts.append("\n".join(main_lines + meta_lines))

        # 全局行列表严格按视觉阅读序排列
        line_entries.sort(key=lambda item: (item["page"], round(item["y0"], 3), round(item["x0"], 3)))
        first_pages_text = "\n\n".join(ordered_page_texts)

        arxiv_match = re.search(r"arXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)", first_pages_text, re.IGNORECASE)
        arxiv_id = arxiv_match.group(1) if arxiv_match else ""
        doi_match = re.search(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", first_pages_text)
        doi = doi_match.group(1).rstrip(".,;)") if doi_match else ""

        # 提取显式年份（刊期年份 / 文章编号年份 / 版权年份 / 英文月份年份）
        extracted_year: int | None = None
        ym = (
            re.search(r"((?:19|20)\d{2})\s*年第\s*\d+\s*期", first_pages_text)
            or re.search(r"文章编号[：:\s]*[\d\-]+\(((?:19|20)\d{2})\)", first_pages_text)
            or re.search(r"(?:Copyright\s*©|©)\s*((?:19|20)\d{2})\b", first_pages_text, re.IGNORECASE)
            or re.search(r"\b((?:19|20)\d{2})\.\s*\d+:\d+", first_pages_text)
            or re.search(
                r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|Spring|Summer|Fall|Winter)\s+((?:19|20)\d{2})\b",
                first_pages_text[:900],
                re.IGNORECASE,
            )
        )
        if ym:
            yr = int(ym.group(1))
            if 1970 <= yr <= 2030:
                extracted_year = yr

        # 提取首页显式 关键词 / Keywords
        keywords: list[str] = []
        kw_m = re.search(
            r"(?:^|\n)\s*(?:关键词|Key\s*words?)\s*[：:]\s*([^\n]+)",
            first_pages_text,
            re.IGNORECASE,
        )
        if kw_m:
            raw_kw_block = re.split(
                r"(?:JEL\s*分类号|JEL\s*codes?|中图分类号|文献标志码|文章编号|\b\d+\s*引言\b|1\s*Introduction)",
                kw_m.group(1),
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0]
            for part in re.split(r"[；;，,、|]+", raw_kw_block):
                kw = re.sub(r"\s+", " ", part).strip(" .。:：")
                if 2 <= len(kw) <= 24 and not kw.isdigit() and kw not in keywords:
                    keywords.append(kw)
            keywords = keywords[:6]

        # 提取首页显式 摘要 / Abstract
        extracted_abstract = ""
        abs_m = re.search(
            r"(?:^|\n)\s*(?:摘\s*要|Abstract)\s*[：:\n]\s*([\s\S]{30,900}?)(?=\n\s*(?:关键词|Key\s*words?|JEL|中图分类号|一、|1[\s.]+Introduction|1\s+引言|0\s+引言)|\Z)",
            first_pages_text,
            re.IGNORECASE,
        )
        if abs_m:
            extracted_abstract = re.sub(r"\s+", " ", abs_m.group(1)).strip()

        # 确定正文主字号（按出现频率粗估）
        body_sz = 10.0
        if all_sizes:
            rounded = Counter(round(s, 1) for s in all_sizes)
            body_sz = float(rounded.most_common(1)[0][0])

        # 仅在首页（y < 0.62）筛选潜在标题行（保留视觉排序后的候选行）
        raw_p0 = [ln for ln in line_entries if ln["page"] == 0 and 0.02 <= ln["y0"] <= 0.62]
        masthead_bottom_y = 0.0
        for ln in raw_p0:
            if ln["y0"] < 0.24 and re.search(
                r"(?:contents\s+lists\s+available\s+at|journal\s+homepage\s*:)", ln["text"], re.IGNORECASE
            ):
                masthead_bottom_y = max(masthead_bottom_y, float(ln["y1"]))
        candidates: list[dict[str, Any]] = []
        for ln in raw_p0:
            if masthead_bottom_y > 0.0 and ln["y0"] <= masthead_bottom_y + 0.002:
                continue
            t_clean = _strip_title_edge_markers(ln["text"])
            if not t_clean or _SUPERSCRIPT_MARKER_RE.match(ln["text"]):
                continue
            if _NOISE_TOP_LINE_RE.match(t_clean) or re.fullmatch(r"[\d\s\-./·]+", t_clean):
                continue
            if is_journal_masthead_or_banner(t_clean, y0=ln["y0"]):
                continue
            if len(t_clean) < 3:
                continue
            candidates.append({**ln, "text": t_clean})

        # 过滤掉单个短刊名/栏目标签
        header_tags = {
            "article",
            "review",
            "research",
            "letter",
            "original article",
            "working paper",
            "working paper series",
            "nber working paper series",
            "discussion paper series",
            "专论",
            "研究论文",
            "综述",
        }
        filtered_cands = [ln for ln in candidates if ln["text"].lower() not in header_tags]
        if filtered_cands:
            candidates = filtered_cands

        extracted_title = ""
        if candidates:
            max_sz = max(ln["size"] for ln in candidates)
            # 找第一组字号接近 max_sz 的连续相邻行合并成完整主副标题
            anchor_idx = next(
                (i for i, ln in enumerate(candidates) if ln["size"] >= max(body_sz * 1.08, max_sz * 0.86)),
                -1,
            )
            if anchor_idx == -1:
                anchor_idx = max(range(len(candidates)), key=lambda i: candidates[i]["size"])
            anchor = candidates[anchor_idx]
            title_lines = [anchor["text"]]
            anchor_caps = bool(re.search(r"[A-Z]", anchor["text"])) and not bool(re.search(r"[a-z]", anchor["text"]))
            prev_ln = anchor
            for nxt in candidates[anchor_idx + 1 : anchor_idx + 6]:
                gap_y = nxt["y0"] - prev_ln["y1"]
                size_ratio = nxt["size"] / max(0.1, anchor["size"])
                nxt_has_lower = bool(re.search(r"[a-z]", nxt["text"]))
                is_subtitle_line = bool(_SUBTITLE_LEAD_RE.match(nxt["text"])) or title_lines[-1].endswith((":", "："))
                # 全大写主标题切换到常规大小写作者行时立刻终止合并（副标题除外）
                if anchor_caps and nxt_has_lower and not is_subtitle_line:
                    break
                max_gap = 0.058 if is_subtitle_line else 0.036
                min_ratio = 0.50 if is_subtitle_line else 0.84
                if (
                    -0.015 <= gap_y <= max_gap
                    and min_ratio <= size_ratio <= 1.18
                    and len(nxt["text"]) >= 2
                    and "@" not in nxt["text"]
                    and not re.match(r"^(?:作者|Author|Abstract|摘要|关键词|Key\s*words|1[\s.]|I[\s.]|一、)", nxt["text"], re.IGNORECASE)
                ):
                    title_lines.append(nxt["text"])
                    prev_ln = nxt
                else:
                    break
            has_cjk = sum(len(re.findall(r"[\u4e00-\u9fff]", t)) for t in title_lines) >= 3
            if has_cjk:
                joined = "".join(
                    (" " + t if idx > 0 and re.match(r"^[A-Za-z0-9]", t) and re.search(r"[A-Za-z0-9]$", title_lines[idx - 1]) else t)
                    for idx, t in enumerate(title_lines)
                )
            else:
                joined = " ".join(title_lines)
            joined = re.sub(r"—{3,}", "——", joined)
            extracted_title = re.sub(r"\s+", " ", joined).strip()

        if is_junk_title(extracted_title):
            meta_title = _normalize_frontmatter_line((doc.metadata or {}).get("title", ""))
            if not is_junk_title(meta_title):
                extracted_title = meta_title

        if is_junk_title(extracted_title) and original_filename:
            orig_stem = Path(original_filename).stem.replace("_", " ").replace("-", " ").strip()
            if not is_junk_title(orig_stem):
                extracted_title = orig_stem

        if is_junk_title(extracted_title):
            stem_fallback = pdf_path.stem.replace("_", " ").replace("-", " ").strip()
            extracted_title = "" if is_junk_title(stem_fallback) else stem_fallback

        # 从前 6 页内页页眉/页脚（兼容「第1期冯旭南：注意力影响投资者的股票交易行为吗？257」）补充中文第一作者线索
        header_authors: list[str] = []
        title_anchor = re.sub(r"[\s\W_]+", "", extracted_title)[:6].lower()
        for hp_idx in range(0, min(page_count, 6)):
            hp = doc[hp_idx]
            hph = float(hp.rect.height) or 1.0
            hd = hp.get_text("dict")
            for hblk in hd.get("blocks", []):
                if hblk.get("type", 0) != 0:
                    continue
                hy0 = hblk["bbox"][1] / hph
                if not (hy0 < 0.16 or hy0 > 0.84):
                    continue
                htxt = _normalize_frontmatter_line(
                    "".join(sp.get("text", "") for hln in hblk.get("lines", []) for sp in hln.get("spans", []))
                )
                stripped_htxt = re.sub(r"^(?:\d{4}\s*年\s*)?(?:第\s*\d+\s*[期卷]\s*)+", "", htxt).strip()
                m_ha = re.match(
                    r"^([\u4e00-\u9fff]{2,4}(?:[、,，]\s*[\u4e00-\u9fff]{2,4})?)\s*[：:]\s*(.+)",
                    stripped_htxt,
                )
                if m_ha:
                    rhs_norm = re.sub(r"[\s\W_]+", "", m_ha.group(2)).lower()
                    if len(title_anchor) >= 5 and title_anchor not in rhs_norm:
                        continue
                    for part in re.split(r"[、,，]+", m_ha.group(1)):
                        nm = part.strip()
                        if 2 <= len(nm) <= 4 and nm not in header_authors:
                            header_authors.append(nm)
                    if header_authors:
                        break
            if header_authors:
                break

        return {
            "title": extracted_title,
            "authors": header_authors,
            "arxiv_id": arxiv_id,
            "doi": doi,
            "keywords": keywords,
            "abstract": extracted_abstract,
            "year": extracted_year,
            "frontmatter_text": re.sub(r"\n{3,}", "\n\n", first_pages_text.strip())[:2400],
        }
    finally:
        doc.close()


_GENERIC_AUTHOR_USERNAMES = {"wentao", "admin", "administrator", "user", "lenovo", "dell", "hp", "asus", "mac", "apple"}


def _clean_heading_display(text: str) -> str:
    """规范化目录展示文本：全角转半角、去除私用区伪符、消除中文全角间隙空白。"""
    s = unicodedata.normalize("NFKC", text or "")
    s = re.sub(r"[\ue000-\uf8ff]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(re.findall(r"[\u4e00-\u9fff]", s)) >= 2:
        s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    return s.strip()


def _is_running_header_line(
    norm_txt: str,
    page_idx: int,
    ny0: float,
    ny1: float,
    doc_title: str = "",
) -> bool:
    """识别并过滤单页或奇偶页交替的期刊/作者页眉页脚与纯页码。"""
    # 兼容 Word/LibreOffice 转 PDF 时夹在页中/偏上偏下的原刊刊期页眉（如「第1期冯旭南：注意力影响...261」）
    if doc_title and re.match(r"^(?:\d{4}\s*年\s*)?第\s*\d+\s*期\s*[\u4e00-\u9fff]{2,4}\s*[：:]", norm_txt):
        dt_core = re.sub(r"[\s\W_]+", "", doc_title.split("——")[0]).lower()
        nt_core = re.sub(r"[\s\W_]+", "", norm_txt).lower()
        if len(dt_core) >= 5 and dt_core[:6] in nt_core and re.search(r"\d+$", norm_txt):
            return True

    if not (ny0 < 0.115 or ny1 > 0.895):
        return False
    if re.fullmatch(r"\d{1,4}", norm_txt):
        return True
    if is_journal_masthead_or_banner(norm_txt, ny0):
        return True
    if page_idx >= 1 and ny0 < 0.11:
        if re.search(r"(?:\d{4}\s*年第\s*\d+\s*期|总第\s*\d+\s*期|^第\s*\d+\s*期$|^General\s*No|^No\.\s*\d+)", norm_txt, re.IGNORECASE):
            return True
        if doc_title:
            dt_core = re.sub(r"[\s\W_]+", "", doc_title.split("——")[0]).lower()
            nt_core = re.sub(r"[\s\W_]+", "", norm_txt).lower()
            if len(dt_core) >= 5 and dt_core[:8] in nt_core and len(nt_core) <= len(dt_core) + 28:
                return True
    return False


def _looks_like_author_or_affiliation_heading(clean_txt: str, page_idx: int, seen_first_section: bool) -> bool:
    """识别作者署名行与单位行，避免被误认为目录章节。"""
    if "@" in clean_txt:
        return True
    if re.search(r"(?:University|Institute|School|College|Department|Laboratory|Academy|大学|学院|研究院|研究所)", clean_txt, re.IGNORECASE):
        return True
    # 英文署名常见角标格式："Lin Tan,1 Xiaoyan Zhang,1" / "Mark S. Seasholes a,1, Guojun Wu b,*"
    if re.search(r"(?:,[a-z]?\d+|\b[a-z],\d+|^\d+(?:,\d+)+\s*,\s*[A-Za-z])", clean_txt):
        return True
    if page_idx == 0 and not seen_first_section:
        if re.fullmatch(r"[\u4e00-\u9fff]{2,4}(?:\s+[\u4e00-\u9fff]{2,4})*", clean_txt):
            if not re.match(r"^(?:摘要|引言|前言|绪论|结语|结论|致谢|附录)$", clean_txt):
                return True
        if re.fullmatch(r"[A-Za-z.\-'\s]{4,40}", clean_txt) and "," in clean_txt:
            return True
    return False


def _classify_academic_heading(
    txt: str,
    *,
    page_idx: int,
    y0: float,
    avg_size: float,
    body_size: float,
    is_bold: bool,
    doc_title: str,
    seen_first_section: bool,
    in_references: bool,
) -> tuple[bool, str, int, str]:
    """高精度中英文双语学术目录分类器，返回 (是否入目, 编号标签, 层级 1-3, 规范标题)。"""
    clean = _clean_heading_display(txt)
    if not clean or len(clean) < 2 or len(clean) > 95:
        return False, "", 0, clean

    # 必须至少包含 2 个有效中英文字符，过滤掉残缺符号/单字母公式变量
    if len(re.findall(r"[A-Za-z\u4e00-\u9fff]", clean)) < 2:
        return False, "", 0, clean

    # 严格屏蔽刊头、副标题、主标题拆行、页眉噪声、收稿日期与作者/机构行
    if is_journal_masthead_or_banner(clean, y0):
        return False, "", 0, clean
    if (
        _SUBTITLE_LEAD_RE.match(clean)
        or _NOISE_TOP_LINE_RE.match(clean)
        or _FOOTNOTE_META_LINE_RE.match(clean)
        or re.search(r"(?:收稿日期|修订日期|基金项目)\s*[：:]", clean)
    ):
        return False, "", 0, clean
    if _looks_like_author_or_affiliation_heading(clean, page_idx, seen_first_section):
        return False, "", 0, clean

    # 拦截文末英文摘要区的无编号短英文词或拼贴英文作者名（如 GUOBiao / Smith）
    if (
        page_idx >= 2
        and seen_first_section
        and not re.search(r"[\u4e00-\u9fff]", clean)
        and len(clean) <= 24
        and not SECTION_HEADING_RE.match(clean)
    ):
        return False, "", 0, clean

    if page_idx == 0 and doc_title:
        dt_norm = _clean_heading_display(doc_title)
        dt_compact = re.sub(r"[\s—\-:：]+", "", dt_norm)
        cl_compact = re.sub(r"[\s—\-:：]+", "", clean)
        if cl_compact and dt_compact and (cl_compact in dt_compact or dt_compact in cl_compact):
            if cl_compact == dt_compact or y0 < 0.30:
                return False, "", 0, clean

    # 进入参考文献区之后，文末英文摘要标题/作者镜像不再进入正文目录（除非明确为 Appendix/附录）
    if in_references and not re.match(r"^(?:Appendix|附录)", clean, re.IGNORECASE):
        return False, "", 0, clean

    # 中文一级章节：一、引言 / 第一部分 / 0 引言 / 1 结论 / 独立命名章节
    m_cn1 = CN_L1_SECTION_RE.match(clean)
    if m_cn1 and not clean.endswith(("。", "；", ";", ",")):
        num_lbl = (m_cn1.group("cn_num") or m_cn1.group("part_num") or m_cn1.group("num0") or "").strip()
        lvl = min(3, num_lbl.count(".") + 1) if "." in num_lbl else 1
        if lvl == 1 and re.match(r"^(?:摘\s*要|Abstract)$", clean, re.IGNORECASE):
            return False, "", 0, clean
        return True, num_lbl, lvl, clean

    # 中文二级子节：（一）制度背景（即使与正文同字号 10pt，只要短且不带句号即可入目）
    m_cn2 = CN_L2_SECTION_RE.match(clean)
    if m_cn2 and not clean.endswith(("。", "；", ";", "，", ",")):
        sub_lbl = m_cn2.group("sub_num").strip()
        if avg_size >= body_size * 0.92 and y0 < 0.90:
            return True, sub_lbl, 2, clean

    # 英文数字/罗马编号或标准命名章节（过滤邮编地址 #4108 或统计数值串）
    if is_bold or avg_size >= body_size * 0.96:
        m_en = SECTION_HEADING_RE.match(clean)
        if m_en and not clean.endswith(".") and "#" not in clean and not re.search(r"\b\d+\.\d+\s+\d+\.\d+\b", clean):
            num_lbl = (m_en.group("num") or "").strip()
            lvl = min(3, num_lbl.rstrip(".").count(".") + 1) if num_lbl else 1
            if is_bold or avg_size >= body_size * 1.04 or re.match(r"^(?:(?:[1-9]|1\d)\.\s+[A-Z])", clean):
                return True, num_lbl, lvl, clean

    # 高字号兜底标题（需位于首页标题之后，且字号明显大于正文、非长句、非回归数值行、非地址行）
    if (
        avg_size >= body_size * 1.22
        and not clean.endswith(("。", ".", "；", ";"))
        and len(clean) <= 42
        and (page_idx > 0 or y0 > 0.25)
        and "#" not in clean
        and not re.match(r"^-?\d+\.\d+", clean)
        and not re.search(r"\b\d+\.\d+\s+.*\b\d+\.\d+\b", clean)
        and not re.search(r"(?:\bRoad\b|\bStreet\b|\bAvenue\b|\bFloor\b|\bRoom\b)", clean, re.IGNORECASE)
    ):
        return True, "", 2 if seen_first_section else 1, clean

    return False, "", 0, clean


def parse_pdf_document(
    pdf_path: str | Path,
    asset_dir: Path,
    paper_id: str,
    original_filename: str = "",
) -> ParsedDocument:
    """解析本地 PDF 文件，自动修补缺字形文档并提取封面、章节目录、图文表公式块与句子级归一化坐标。"""
    pdf_path = Path(pdf_path)
    asset_dir.mkdir(parents=True, exist_ok=True)
    figures_dir = asset_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)

    # 入库解析前优先检测并修补空轮廓（.notdef）缺失汉字的 PDF
    repair_missing_glyph_pdf_if_needed(pdf_path)

    frontmatter = extract_pdf_frontmatter(pdf_path, original_filename=original_filename)
    doc = fitz.open(str(pdf_path))
    try:
        return _parse_opened_pdf_document(doc, pdf_path, asset_dir, figures_dir, paper_id, original_filename, frontmatter)
    finally:
        doc.close()


def _parse_opened_pdf_document(
    doc: fitz.Document,
    pdf_path: Path,
    asset_dir: Path,
    figures_dir: Path,
    paper_id: str,
    original_filename: str,
    frontmatter: dict[str, Any],
) -> ParsedDocument:
    page_count = len(doc)

    # 1. 生成封面缩略图
    if page_count > 0:
        cover_pix = doc[0].get_pixmap(dpi=160, alpha=False)
        cover_pix.save(str(asset_dir / "cover.png"))

    pages_dict_blocks: list[list[dict[str, Any]]] = []
    page_heights: list[float] = []
    page_widths: list[float] = []
    first_pages_text = ""

    for p_idx in range(page_count):
        page = doc[p_idx]
        page_widths.append(float(page.rect.width))
        page_heights.append(float(page.rect.height))
        d = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_DEHYPHENATE * 0)
        pages_dict_blocks.append(d.get("blocks", []))
        if p_idx < 2:
            first_pages_text += "\n" + page.get_text("text")

    # 提取元数据线索
    arxiv_match = re.search(r"arXiv:\s*(\d{4}\.\d{4,5}(?:v\d+)?)", first_pages_text, re.IGNORECASE)
    arxiv_id = arxiv_match.group(1) if arxiv_match else ""
    doi_match = re.search(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", first_pages_text)
    doi = doi_match.group(1).rstrip(".,;)") if doi_match else ""

    repeated_hf = _detect_repeated_headers_footers(pages_dict_blocks, page_heights)
    body_size = _extract_body_font_size(pages_dict_blocks)

    # 第一遍：按页提取图片、表格、以及经过过滤和阅读序排列的文本块
    all_items: list[dict[str, Any]] = []
    doc_title = ""
    doc_authors: list[str] = []

    for p_idx in range(page_count):
        page_num = p_idx + 1
        page = doc[p_idx]
        pw, ph = page_widths[p_idx], page_heights[p_idx]

        fig_boxes = _extract_figure_regions(page)
        table_objs = _extract_tables(page, fig_boxes)

        # 裁剪并保存插图 PNG（与页面可视区求交并跳过越界/零尺寸残影图，防止 PyMuPDF bandwriter 异常）
        page_visual_items: list[dict[str, Any]] = []
        for f_idx, fb in enumerate(fig_boxes):
            clip = fitz.Rect(fb[0], fb[1], fb[2], fb[3]) & page.rect
            if clip.is_empty or clip.is_infinite or clip.width < 8 or clip.height < 8:
                continue
            fig_file = figures_dir / f"p{page_num}_fig{f_idx}.png"
            try:
                pix = page.get_pixmap(dpi=220, clip=clip, alpha=False)
                if pix.width < 4 or pix.height < 4:
                    continue
                if pix.n - pix.alpha not in (1, 3):
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                pix.save(str(fig_file))
            except Exception:
                continue
            cfb = (clip.x0, clip.y0, clip.x1, clip.y1)
            page_visual_items.append(
                {
                    "kind": "figure",
                    "page": page_num,
                    "bbox_abs": cfb,
                    "bbox": [round(cfb[0] / pw, 5), round(cfb[1] / ph, 5), round(cfb[2] / pw, 5), round(cfb[3] / ph, 5)],
                    "image_path": str(fig_file),
                    "column_index": 0 if (cfb[0] + cfb[2]) * 0.5 < pw * 0.5 or (cfb[2] - cfb[0]) > pw * 0.52 else 1,
                    "is_full_width": (cfb[2] - cfb[0]) > pw * 0.52,
                }
            )

        for t_obj in table_objs:
            tb = t_obj["bbox_abs"]
            page_visual_items.append(
                {
                    "kind": "table",
                    "page": page_num,
                    "bbox_abs": tb,
                    "bbox": t_obj["bbox"],
                    "table_json": {"rows_en": t_obj["rows_en"], "rows_zh": t_obj["rows_zh"]},
                    "column_index": 0 if (tb[0] + tb[2]) * 0.5 < pw * 0.5 or (tb[2] - tb[0]) > pw * 0.52 else 1,
                    "is_full_width": (tb[2] - tb[0]) > pw * 0.52,
                }
            )

        # 仅按 block 编号跳过旋转水印块（绝对不能用斜向水印的整页外接矩形误伤同页居中标题！）
        words_raw = page.get_text("words")
        bad_rot_bnos: set[int] = set()
        for b in pages_dict_blocks[p_idx]:
            if b.get("type", 0) != 0:
                continue
            lns = b.get("lines", [])
            if lns and all(_is_rotated_line_dir(ln.get("dir")) for ln in lns):
                bad_rot_bnos.add(int(b.get("number", -1)))

        words_by_block: dict[int, list[WordToken]] = {}
        for w_item in words_raw:
            wx0, wy0, wx1, wy1, wtext, bno, lno, wno = w_item
            if int(bno) in bad_rot_bnos:
                continue
            # 跳过落入插图或表格内部的文本
            w_center = ((wx0 + wx1) * 0.5, (wy0 + wy1) * 0.5)
            inside_visual = False
            for fb in fig_boxes:
                if fb[0] <= w_center[0] <= fb[2] and fb[1] <= w_center[1] <= fb[3]:
                    inside_visual = True
                    break
            if not inside_visual:
                for t_obj in table_objs:
                    tb = t_obj["bbox_abs"]
                    if tb[0] <= w_center[0] <= tb[2] and tb[1] <= w_center[1] <= tb[3]:
                        inside_visual = True
                        break
            if inside_visual:
                continue

            words_by_block.setdefault(int(bno), []).append(
                WordToken(
                    text=str(wtext),
                    page=page_num,
                    x0=float(wx0) / pw,
                    y0=float(wy0) / ph,
                    x1=float(wx1) / pw,
                    y1=float(wy1) / ph,
                    line_id=(page_num, int(bno), int(lno)),
                )
            )

        page_raw_blocks: list[RawTextBlock] = []
        for b in pages_dict_blocks[p_idx]:
            if b.get("type", 0) != 0:
                continue
            bno = int(b.get("number", -1))
            bx0, by0, bx1, by1 = b["bbox"]
            nx0, ny0, nx1, ny1 = bx0 / pw, by0 / ph, bx1 / pw, by1 / ph

            # 过滤左侧/右侧边栏及斜向旋转水印文字（如 45° 斜向期刊水印与 arXiv 竖排时间戳）
            lns = b.get("lines", [])
            is_rotated = bool(lns) and all(_is_rotated_line_dir(ln.get("dir")) for ln in lns)
            if is_rotated:
                continue

            tokens = words_by_block.get(bno, [])
            if not tokens:
                continue

            full_txt = " ".join(t.text for t in tokens).strip()
            if not full_txt:
                continue

            norm_full_txt = _normalize_frontmatter_line(full_txt)
            # 过滤页眉页脚、重复短水印、刊期页眉与纯页码
            norm_hash = _normalize_frontmatter_line(re.sub(r"\d+", "#", norm_full_txt)).strip()
            if norm_hash in repeated_hf and (ny0 < 0.115 or ny1 > 0.895 or len(norm_hash) <= 32):
                continue
            if _is_running_header_line(norm_full_txt, p_idx, ny0, ny1, frontmatter.get("title") or doc_title):
                continue

            # 计算平均字号与加粗占比
            total_chars = 0
            weighted_size = 0.0
            bold_chars = 0
            for ln in lns:
                if _is_rotated_line_dir(ln.get("dir")):
                    continue
                for sp in ln.get("spans", []):
                    st = sp.get("text", "").strip()
                    if not st:
                        continue
                    c_len = len(st)
                    total_chars += c_len
                    weighted_size += float(sp.get("size", body_size)) * c_len
                    if _is_bold_font(str(sp.get("font", "")), int(sp.get("flags", 0))):
                        bold_chars += c_len
            avg_size = (weighted_size / total_chars) if total_chars > 0 else body_size
            is_bold = (bold_chars / max(1, total_chars)) > 0.55

            # 将包含多自然段的 PyMuPDF 块拆分为独立逻辑自然段
            token_chunks = _split_tokens_by_paragraphs(tokens, nx0, nx1)
            for chunk_tokens in token_chunks:
                txt = " ".join(t.text for t in chunk_tokens).strip()
                if not txt:
                    continue
                cx0 = min(t.x0 for t in chunk_tokens)
                cy0 = min(t.y0 for t in chunk_tokens)
                cx1 = max(t.x1 for t in chunk_tokens)
                cy1 = max(t.y1 for t in chunk_tokens)

                # 按子块垂直范围单独核算平均字号与加粗比例，避免短标题被同块正文拉低字号
                c_chars = 0
                c_wsize = 0.0
                c_bold = 0
                for ln in lns:
                    if _is_rotated_line_dir(ln.get("dir")):
                        continue
                    ly0 = ln["bbox"][1] / ph
                    ly1 = ln["bbox"][3] / ph
                    if ly1 < cy0 - 0.004 or ly0 > cy1 + 0.004:
                        continue
                    for sp in ln.get("spans", []):
                        st = sp.get("text", "").strip()
                        if not st:
                            continue
                        cl = len(st)
                        c_chars += cl
                        c_wsize += float(sp.get("size", avg_size)) * cl
                        if _is_bold_font(str(sp.get("font", "")), int(sp.get("flags", 0))):
                            c_bold += cl
                chunk_avg_size = (c_wsize / c_chars) if c_chars > 0 else avg_size
                chunk_is_bold = (c_bold / max(1, c_chars)) > 0.55 if c_chars > 0 else is_bold

                bw_norm = cx1 - cx0
                xc_norm = (cx0 + cx1) * 0.5
                is_full = (cx0 < 0.44 and cx1 > 0.56 and bw_norm > 0.44)
                col_idx = 0 if (is_full or xc_norm < 0.5) else 1

                raw_blk = RawTextBlock(
                    page=page_num,
                    x0=cx0,
                    y0=cy0,
                    x1=cx1,
                    y1=cy1,
                    text=txt,
                    tokens=chunk_tokens,
                    avg_size=chunk_avg_size,
                    is_bold=chunk_is_bold,
                    column_index=col_idx,
                    is_full_width=is_full,
                )

                # 判定块类型
                clean_blk_txt = _clean_heading_display(txt)
                if (
                    p_idx == 0
                    and chunk_avg_size >= body_size * 1.32
                    and not doc_title
                    and len(clean_blk_txt) > 5
                    and cy0 < 0.45
                    and not is_junk_title(clean_blk_txt)
                    and not is_journal_masthead_or_banner(clean_blk_txt, cy0)
                ):
                    doc_title = _normalize_frontmatter_line(_strip_title_edge_markers(clean_blk_txt))
                    raw_blk.block_type = "heading"
                    raw_blk.level = 1
                elif CAPTION_RE.match(txt):
                    raw_blk.block_type = "caption"
                elif _looks_like_equation(txt, bw_norm, xc_norm, chunk_avg_size, body_size):
                    raw_blk.block_type = "equation"
                elif cy0 > 0.82 and FOOTNOTE_RE.match(txt):
                    raw_blk.block_type = "footnote"
                else:
                    is_hd, h_num, h_lvl, _ = _classify_academic_heading(
                        txt,
                        page_idx=p_idx,
                        y0=cy0,
                        avg_size=chunk_avg_size,
                        body_size=body_size,
                        is_bold=chunk_is_bold,
                        doc_title=frontmatter.get("title") or doc_title,
                        seen_first_section=True,
                        in_references=False,
                    )
                    if is_hd:
                        raw_blk.block_type = "heading"
                        raw_blk.number_label = h_num
                        raw_blk.level = h_lvl

                page_raw_blocks.append(raw_blk)

        # 判定当前页是否属于双栏布局（只有存在至少 2 组左右半页互不跨中线的正文块才按双栏划分）
        left_narrow = [
            rb for rb in page_raw_blocks
            if not rb.is_full_width and rb.x1 <= 0.51 and len(rb.text) >= 25 and 0.10 < rb.y0 < 0.88
        ]
        right_narrow = [
            rb for rb in page_raw_blocks
            if not rb.is_full_width and rb.x0 >= 0.49 and len(rb.text) >= 25 and 0.10 < rb.y0 < 0.88
        ]
        has_vertical_overlap = any(
            not (lb.y1 < rb.y0 or rb.y1 < lb.y0)
            for lb in left_narrow
            for rb in right_narrow
        )
        is_two_col_page = len(left_narrow) >= 2 and len(right_narrow) >= 2 and has_vertical_overlap

        # 确定双栏区域上下边界，确保标题不会错误排在正文后面
        col_top_y = min((min(b.y0 for b in left_narrow), min(b.y0 for b in right_narrow))) if is_two_col_page else 1.0
        col_bot_y = max((max(b.y1 for b in left_narrow), max(b.y1 for b in right_narrow))) if is_two_col_page else 0.0

        page_combined: list[dict[str, Any]] = []
        for rb in page_raw_blocks:
            if not is_two_col_page:
                rb.column_index = 0
                band = 0
                y_sort = round(rb.y0, 2)
            else:
                if rb.is_full_width and rb.y1 <= col_top_y + 0.02:
                    band = 0
                elif rb.is_full_width and rb.y0 >= col_bot_y - 0.02:
                    band = 3
                else:
                    band = 1 if rb.column_index == 0 else 2
                y_sort = round(rb.y0, 3)
            page_combined.append({"kind": "text", "band": band, "y": y_sort, "x": rb.x0, "raw": rb})

        for vi in page_visual_items:
            y_norm = vi["bbox"][1]
            x_norm = vi["bbox"][0]
            if not is_two_col_page:
                vi["column_index"] = 0
                band = 0
                y_sort = round(y_norm, 2)
            else:
                if vi["is_full_width"] and vi["bbox"][3] <= col_top_y + 0.02:
                    band = 0
                elif vi["is_full_width"] and y_norm >= col_bot_y - 0.02:
                    band = 3
                else:
                    band = 1 if vi["column_index"] == 0 else 2
                y_sort = round(y_norm, 3)
            page_combined.append({"kind": vi["kind"], "band": band, "y": y_sort, "x": x_norm, "visual": vi})

        page_combined.sort(key=lambda item: (item["band"], item["y"], round(item["x"], 3)))
        all_items.extend(page_combined)

    # 第二遍：全局遍历，执行跨栏/跨页段落合并、公式截图兜底、References 识别
    sections: list[dict[str, Any]] = []
    blocks: list[dict[str, Any]] = []
    sentences: list[dict[str, Any]] = []

    in_references = False
    abstract_parts: list[str] = []
    in_abstract = False
    pending_raw: RawTextBlock | None = None
    block_order = 0
    seen_first_section = False

    def flush_raw_block(rb: RawTextBlock) -> None:
        nonlocal block_order, in_references, in_abstract, seen_first_section
        b_id = f"{paper_id}_b{block_order}"
        order_idx = block_order
        block_order += 1

        b_type = "reference" if in_references else rb.block_type

        if b_type == "heading":
            eff_title = frontmatter.get("title") or doc_title
            should_include, h_num, h_lvl, clean_sec_title = _classify_academic_heading(
                rb.text,
                page_idx=rb.page - 1,
                y0=rb.y0,
                avg_size=rb.avg_size,
                body_size=body_size,
                is_bold=rb.is_bold,
                doc_title=eff_title,
                seen_first_section=seen_first_section,
                in_references=in_references,
            )
            low_title = clean_sec_title.lower()
            if low_title in {"references", "bibliography", "参考文献"}:
                in_references = True
                b_type = "heading"
                in_abstract = False
                should_include = True
                h_lvl = 1
            elif "abstract" in low_title or "摘要" in low_title:
                in_abstract = True
            elif should_include:
                in_abstract = False
                seen_first_section = True

            if should_include:
                sections.append(
                    {
                        "id": f"{paper_id}_sec{len(sections)}",
                        "paper_id": paper_id,
                        "level": h_lvl or rb.level or 1,
                        "number_label": h_num or rb.number_label,
                        "title_en": clean_sec_title,
                        "title_zh": "",
                        "page_num": rb.page,
                        "block_id": b_id,
                        "order_index": len(sections),
                    }
                )
        elif in_abstract and b_type == "paragraph" and len(abstract_parts) < 3:
            abstract_parts.append(rb.text.strip())

        latex_val = ""
        eq_img_path = ""
        if b_type == "equation":
            latex_val = _normalize_unicode_math(rb.text.strip())
            # 同时裁出高清公式图兜底，防止复杂分数/矩阵文字提取不全时失真
            p_obj = doc[rb.page - 1]
            pw, ph = page_widths[rb.page - 1], page_heights[rb.page - 1]
            pad_x, pad_y = 0.015, 0.008
            clip = fitz.Rect(
                max(0, (rb.x0 - pad_x) * pw),
                max(0, (rb.y0 - pad_y) * ph),
                min(pw, (rb.x1 + pad_x) * pw),
                min(ph, (rb.y1 + pad_y) * ph),
            )
            eq_file = figures_dir / f"{b_id}_eq.png"
            p_obj.get_pixmap(dpi=220, clip=clip, alpha=False).save(str(eq_file))
            eq_img_path = str(eq_file)

        # 生成句子级坐标单元（针对 paragraph / caption / footnote）
        block_sents: list[dict[str, Any]] = []
        if b_type in {"paragraph", "caption", "footnote"}:
            split_res = split_tokens_into_sentences(rb.tokens)
            for s_idx, s_data in enumerate(split_res):
                sid = f"{b_id}_s{s_idx}"
                sent_rec = {
                    "id": sid,
                    "paper_id": paper_id,
                    "block_id": b_id,
                    "sent_index": s_idx,
                    "text_en": s_data["text_en"],
                    "text_zh": "",
                    "rects": s_data["rects"],
                }
                block_sents.append(sent_rec)
                sentences.append(sent_rec)
        elif b_type == "heading":
            sid = f"{b_id}_s0"
            from .sentence_splitter import aggregate_rects
            sent_rec = {
                "id": sid,
                "paper_id": paper_id,
                "block_id": b_id,
                "sent_index": 0,
                "text_en": rb.text.strip(),
                "text_zh": "",
                "rects": aggregate_rects(rb.tokens),
            }
            sentences.append(sent_rec)

        full_text_en = " ".join(s["text_en"] for s in block_sents) if block_sents else rb.text.strip()
        blocks.append(
            {
                "id": b_id,
                "paper_id": paper_id,
                "page_num": rb.page,
                "order_index": order_idx,
                "column_index": rb.column_index,
                "block_type": b_type,
                "bbox": [round(rb.x0, 5), round(rb.y0, 5), round(rb.x1, 5), round(rb.y1, 5)],
                "text_en": full_text_en,
                "text_zh": "",
                "latex_or_html": latex_val,
                "table_json": None,
                "image_path": eq_img_path,
                "is_hidden": 0,
            }
        )

    for item in all_items:
        if item["kind"] == "text":
            cur_raw: RawTextBlock = item["raw"]
            if pending_raw is not None:
                # 合并紧邻同字号折行长章节标题（如「2 龙虎榜国有会员的客户群体是知」+「情交易者吗？」）
                if (
                    pending_raw.block_type == "heading"
                    and cur_raw.block_type == "heading"
                    and pending_raw.page == cur_raw.page
                    and abs(cur_raw.y0 - pending_raw.y1) < 0.032
                    and abs(cur_raw.avg_size - pending_raw.avg_size) <= 1.2
                    and len(pending_raw.text) < 42
                    and not pending_raw.text.strip().endswith(("？", "?", "。", "."))
                    and not CN_L1_SECTION_RE.match(_clean_heading_display(cur_raw.text))
                    and not CN_L2_SECTION_RE.match(_clean_heading_display(cur_raw.text))
                ):
                    pending_raw.tokens.extend(cur_raw.tokens)
                    clean_p = _clean_heading_display(pending_raw.text)
                    clean_c = _clean_heading_display(cur_raw.text)
                    has_cjk_join = bool(re.search(r"[\u4e00-\u9fff]$", clean_p) and re.search(r"^[\u4e00-\u9fff]", clean_c))
                    pending_raw.text = (clean_p + clean_c) if has_cjk_join else (clean_p + " " + clean_c)
                    pending_raw.x0 = min(pending_raw.x0, cur_raw.x0)
                    pending_raw.y0 = min(pending_raw.y0, cur_raw.y0)
                    pending_raw.x1 = max(pending_raw.x1, cur_raw.x1)
                    pending_raw.y1 = max(pending_raw.y1, cur_raw.y1)
                    continue
                if _should_merge_paragraphs(pending_raw, cur_raw, body_size):
                    pending_raw.tokens.extend(cur_raw.tokens)
                    pending_raw.text = pending_raw.text.rstrip() + " " + cur_raw.text.lstrip()
                    if pending_raw.page == cur_raw.page:
                        pending_raw.x0 = min(pending_raw.x0, cur_raw.x0)
                        pending_raw.y0 = min(pending_raw.y0, cur_raw.y0)
                        pending_raw.x1 = max(pending_raw.x1, cur_raw.x1)
                        pending_raw.y1 = max(pending_raw.y1, cur_raw.y1)
                    continue
                else:
                    flush_raw_block(pending_raw)
                    pending_raw = cur_raw
            else:
                pending_raw = cur_raw
        else:
            if pending_raw is not None:
                flush_raw_block(pending_raw)
                pending_raw = None
            vi = item["visual"]
            b_id = f"{paper_id}_b{block_order}"
            order_idx = block_order
            block_order += 1
            blocks.append(
                {
                    "id": b_id,
                    "paper_id": paper_id,
                    "page_num": vi["page"],
                    "order_index": order_idx,
                    "column_index": vi["column_index"],
                    "block_type": vi["kind"],
                    "bbox": vi["bbox"],
                    "text_en": "",
                    "text_zh": "",
                    "latex_or_html": "",
                    "table_json": vi.get("table_json"),
                    "image_path": vi.get("image_path", ""),
                    "is_hidden": 0,
                }
            )

    if pending_raw is not None:
        flush_raw_block(pending_raw)

    # 兜底提取标题（优先多行首页标题提取结果，绝不落回 source.pdf）
    fm_title = frontmatter.get("title") or ""
    if is_junk_title(doc_title) and fm_title:
        doc_title = fm_title
    elif fm_title and (len(fm_title) > len(doc_title) or doc_title in fm_title):
        doc_title = fm_title

    if is_junk_title(doc_title):
        meta_title = (doc.metadata or {}).get("title", "").strip()
        if not is_junk_title(meta_title):
            doc_title = meta_title

    if is_junk_title(doc_title) and original_filename:
        orig_stem = Path(original_filename).stem.replace("_", " ").replace("-", " ").strip()
        if not is_junk_title(orig_stem):
            doc_title = orig_stem

    if is_junk_title(doc_title):
        stem_fallback = pdf_path.stem.replace("_", " ").replace("-", " ").strip()
        doc_title = stem_fallback if not is_junk_title(stem_fallback) else "未命名文献"

    # 从页眉或元数据提取作者（过滤掉系统用户名如 wentao / admin）
    meta_author = (doc.metadata or {}).get("author", "").strip()
    if meta_author and meta_author.lower() not in _GENERIC_AUTHOR_USERNAMES:
        doc_authors = [a.strip() for a in re.split(r"[,;]", meta_author) if a.strip()][:8]
    if not doc_authors and frontmatter.get("authors"):
        doc_authors = list(frontmatter["authors"])[:8]

    return ParsedDocument(
        title=doc_title,
        authors=doc_authors,
        abstract=" ".join(abstract_parts),
        arxiv_id=arxiv_id,
        doi=doi,
        page_count=page_count,
        sections=sections,
        blocks=blocks,
        sentences=sentences,
    )
