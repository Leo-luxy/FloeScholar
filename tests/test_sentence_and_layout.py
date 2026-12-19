"""单元测试：学术感知分句器、双栏版面推断、跨栏拼段与 References 跳过。"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import fitz

from backend.services.pdf_layout_engine import parse_pdf_document
from backend.services.sentence_splitter import split_plain_text_into_sentences


def _build_two_column_academic_pdf(pdf_path: Path) -> None:
    """使用 PyMuPDF 构造标准双栏学术测试 PDF，覆盖跨栏连字符、缩写与 References。"""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    # 通栏标题
    page.insert_text((72, 65), "Neural Sequence Transduction with Attention", fontsize=16, fontname="helv")

    # 1. Abstract 标题与跨栏段落测试
    page.insert_text((45, 115), "1 Introduction", fontsize=12, fontname="helv")

    # 左栏段落（故意包含 Fig. 1、et al. 以及末尾未闭合断词连字符跨到右栏）
    left_lines = [
        "Vaswani et al. showed in Fig. 1 that",
        "recurrence limits parallelization. In",
        "Eq. (2), we set d_model = 512 and",
        "evaluate sequence trans-",
    ]
    y = 140
    for ln in left_lines:
        page.insert_text((45, y), ln, fontsize=10, fontname="helv")
        y += 15

    # 右栏继续上一句的连字符与新句，紧接着 2 Methods 与 References
    right_lines = [
        "duction models on WMT benchmarks.",
        "This completes the introduction.",
    ]
    y = 140
    for ln in right_lines:
        page.insert_text((315, y), ln, fontsize=10, fontname="helv")
        y += 15

    page.insert_text((315, 200), "References", fontsize=12, fontname="helv")
    page.insert_text((315, 222), "[1] Bahdanau et al. Neural machine translation. ICLR 2015.", fontsize=9.5, fontname="helv")
    page.insert_text((315, 240), "[2] Hochreiter and Schmidhuber. LSTM. 1997.", fontsize=9.5, fontname="helv")

    doc.save(str(pdf_path))
    doc.close()


class TestSentenceAndLayout(unittest.TestCase):
    def test_academic_abbreviations_protected(self) -> None:
        txt = (
            "Vaswani et al. showed in Fig. 1 and Eq. (2) that self-attention works well, "
            "i.e. it replaces recurrence. However, Sec. 3.2 explains the scaling factor."
        )
        sents = split_plain_text_into_sentences(txt)
        self.assertEqual(len(sents), 2)
        self.assertIn("Vaswani et al. showed in Fig. 1", sents[0])
        self.assertTrue(sents[1].startswith("However, Sec. 3.2"))

    def test_two_column_cross_col_merge_and_references_skip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_path = tmp_dir / "two_col.pdf"
            asset_dir = tmp_dir / "assets"
            _build_two_column_academic_pdf(pdf_path)

            parsed = parse_pdf_document(pdf_path, asset_dir, "demo_p1")
            self.assertEqual(parsed.page_count, 1)
            self.assertTrue((asset_dir / "cover.png").exists())

            # 查找正文段落块：左栏和右栏的跨栏断句应合并为同一个 paragraph
            para_blocks = [b for b in parsed.blocks if b["block_type"] == "paragraph"]
            self.assertGreaterEqual(len(para_blocks), 1)
            merged_text = para_blocks[0]["text_en"]
            self.assertIn("transduction", merged_text)
            self.assertIn("Vaswani et al.", merged_text)

            # 句子拆分及跨栏归一化坐标检查
            para_sents = [s for s in parsed.sentences if s["block_id"] == para_blocks[0]["id"]]
            self.assertEqual(len(para_sents), 3)
            for s in para_sents:
                self.assertTrue(len(s["rects"]) >= 1)
                for r in s["rects"]:
                    self.assertGreaterEqual(r["x"], 0.0)
                    self.assertLessEqual(r["x"] + r["w"], 1.01)
                    self.assertGreaterEqual(r["y"], 0.0)
                    self.assertLessEqual(r["y"] + r["h"], 1.01)

            # References 之后的条目应标记为 reference，不计入可翻译段落
            ref_blocks = [b for b in parsed.blocks if b["block_type"] == "reference"]
            self.assertGreaterEqual(len(ref_blocks), 1)

    def test_single_column_narrow_heading_before_wide_body(self) -> None:
        """单栏论文中，左偏窄标题必须排在其下方的宽正文段落之前。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_path = tmp_dir / "single_col.pdf"
            doc = fitz.open()
            page = doc.new_page(width=595, height=842)
            page.insert_text((100, 75), "1 Introduction", fontsize=12, fontname="helv")
            page.insert_text(
                (100, 105),
                "Recurrent neural networks have long been established as state of the art in sequence modeling.",
                fontsize=10,
                fontname="helv",
            )
            page.insert_text((100, 145), "2 Background", fontsize=12, fontname="helv")
            page.insert_text(
                (100, 170),
                "The goal of reducing sequential computation also forms the foundation of several recent models.",
                fontsize=10,
                fontname="helv",
            )
            doc.save(str(pdf_path))
            doc.close()

            parsed = parse_pdf_document(pdf_path, tmp_dir / "assets", "single_p1")
            texts = [b["text_en"] for b in parsed.blocks]
            self.assertEqual(texts[0], "1 Introduction")
            self.assertTrue(texts[1].startswith("Recurrent neural networks"))
            self.assertEqual(texts[2], "2 Background")
            self.assertTrue(texts[3].startswith("The goal of reducing"))

    def test_single_column_rect_not_split_at_midline(self) -> None:
        """单栏长句同一行跨越 x=0.5 中线时应合并为连续行框，不能劈成左右两半。"""
        from backend.services.sentence_splitter import WordToken, aggregate_rects
        tokens = [
            WordToken(text="We", page=1, x0=0.20, y0=0.50, x1=0.23, y1=0.514, line_id=(1, 0, 0)),
            WordToken(text="propose", page=1, x0=0.24, y0=0.50, x1=0.31, y1=0.514, line_id=(1, 0, 0)),
            WordToken(text="Transformer", page=1, x0=0.47, y0=0.50, x1=0.56, y1=0.514, line_id=(1, 0, 0)),
            WordToken(text="architecture.", page=1, x0=0.57, y0=0.50, x1=0.70, y1=0.514, line_id=(1, 0, 0)),
        ]
        # 确保中间紧邻词间隔小于 0.038 才合并，模拟正常单栏换行连续词
        tokens_dense = [
            WordToken(text="We", page=1, x0=0.20, y0=0.50, x1=0.32, y1=0.514, line_id=(1, 0, 0)),
            WordToken(text="propose", page=1, x0=0.33, y0=0.50, x1=0.48, y1=0.514, line_id=(1, 0, 0)),
            WordToken(text="Transformer", page=1, x0=0.49, y0=0.50, x1=0.61, y1=0.514, line_id=(1, 0, 0)),
            WordToken(text="architecture.", page=1, x0=0.62, y0=0.50, x1=0.74, y1=0.514, line_id=(1, 0, 0)),
        ]
        rects = aggregate_rects(tokens_dense)
        self.assertEqual(len(rects), 1)
        self.assertAlmostEqual(rects[0]["x"], 0.20, places=3)
        self.assertAlmostEqual(rects[0]["w"], 0.54, places=3)

    def test_rotated_watermark_filtered_and_bilingual_sections_extracted(self) -> None:
        """45° 斜向期刊水印与副标题不得进入目录，居中「一、引言」「（一）制度背景」「参考文献」应完整提取。"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            pdf_path = tmp_dir / "watermark_toc.pdf"
            doc = fitz.open()
            for pno in range(3):
                pg = doc.new_page(width=595, height=842)
                # 每页中央放置 45° 斜向大字水印「金融研究」
                pg.insert_text(
                    (200, 500),
                    "金融研究",
                    fontname="china-ss",
                    fontsize=72,
                    rotate=0,
                    morph=(fitz.Point(200, 500), fitz.Matrix(0.707, -0.707, 0.707, 0.707, 0, 0)),
                    color=(0.8, 0.8, 0.8),
                )
                if pno == 0:
                    pg.insert_text((160, 120), "投资者关注与市场反应", fontname="china-ss", fontsize=20)
                    pg.insert_text((140, 152), "———来自中国证券交易所的证据", fontname="china-ss", fontsize=13)
                    pg.insert_text((260, 320), "一、引　言", fontname="china-ss", fontsize=14)
                    pg.insert_text((70, 355), "投资者关注对资产价格具有重要影响，本文基于自然实验展开研究。", fontname="china-ss", fontsize=10.5)
                elif pno == 1:
                    pg.insert_text((240, 140), "二、研究设计", fontname="china-ss", fontsize=14)
                    pg.insert_text((70, 175), "（一）制度背景", fontname="china-ss", fontsize=10.5)
                    pg.insert_text((70, 200), "证券交易公开信息又称龙虎榜，每日收盘后公布。", fontname="china-ss", fontsize=10.5)
                else:
                    pg.insert_text((255, 180), "参考文献", fontname="china-ss", fontsize=14)
                    pg.insert_text((70, 210), "[1] Barber B M, Odean T. All That Glitters. 2008.", fontname="helv", fontsize=9.5)
            doc.save(str(pdf_path))
            doc.close()

            parsed = parse_pdf_document(pdf_path, tmp_dir / "assets", "wm_p1")
            titles = [s["title_en"] for s in parsed.sections]
            self.assertNotIn("金融研究", titles)
            self.assertFalse(any("来自中国证券交易所" in t for t in titles))
            self.assertIn("一、引言", titles)
            self.assertIn("二、研究设计", titles)
            self.assertIn("(一)制度背景", titles)
            self.assertIn("参考文献", titles)

    def test_offpage_vector_figure_clipped_and_kerning_split_title_merged(self) -> None:
        """页外负坐标矢量图不得引发零宽 pixmap 崩溃；同行字距拆分标题应水平拼接完整。"""
        with tempfile.TemporaryDirectory() as td:
            tmp_dir = Path(td)
            pdf_path = tmp_dir / "offpage_and_kern.pdf"
            doc = fitz.open()
            pg = doc.new_page(width=612, height=792)
            # 在页外负坐标放置密集矢量矩形，模拟 ICLR PDF 页外残留图形
            for i in range(8):
                y = 200 + i * 24
                pg.draw_rect(fitz.Rect(-420, y, -250, y + 16), color=(0, 0, 0), width=1.0)
            # 同一基线水平拆分的字距片段（模拟 1997 LSTM 论文首页：字距 < 1pt 词内紧邻，词间距 ~6pt）
            x = 185.0
            for seg, gap in [("LONG", 6.0), ("SHOR", 0.4), ("T-TERM", 6.0), ("MEMOR", 0.4), ("Y", 0.0)]:
                pg.insert_text((x, 80), seg, fontsize=15)
                x += fitz.get_text_length(seg, fontsize=15) + gap
            pg.insert_text((240, 118), "Sepp Hochreiter", fontsize=10)
            pg.insert_text((72, 160), "Abstract: Learning to store information over extended time intervals.", fontsize=10)
            doc.save(str(pdf_path))
            doc.close()

            parsed = parse_pdf_document(pdf_path, tmp_dir / "assets", "off_p1")
            self.assertEqual(parsed.page_count, 1)
            self.assertIn("LONG", parsed.title)
            self.assertIn("SHORT-TERM", parsed.title)
            self.assertIn("MEMORY", parsed.title)


if __name__ == "__main__":
    unittest.main()
