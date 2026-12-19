"""PaperList 开箱即用示例数据初始化脚本（仅在数据库论文库为空时写入）。"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import uuid
from pathlib import Path

import fitz
import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.db import db_session, init_db, utc_now_iso
from backend.routers.library import import_pdf_file_core

ATTENTION_FALLBACK_ZH = {
    "Abstract": "摘要",
    "1 Introduction": "1 引言",
    "2 Background": "2 背景",
    "3 Model Architecture": "3 模型架构",
    "3.1 Encoder and Decoder Stacks": "3.1 编码器和解码器堆叠",
    "3.2 Attention": "3.2 注意力",
    "3.2.1 Scaled Dot-Product Attention": "3.2.1 缩放点积注意力",
    "3.2.2 Multi-Head Attention": "3.2.2 多头注意力",
    "3.2.3 Applications of Attention in our Model": "3.2.3 注意力在我们模型中的应用",
    "3.3 Position-wise Feed-Forward Networks": "3.3 逐位置前馈网络",
    "3.4 Embeddings and Softmax": "3.4 嵌入与 Softmax",
    "3.5 Positional Encoding": "3.5 位置编码",
    "4 Why Self-Attention": "4 为什么用自注意力",
    "5 Training": "5 训练",
    "6 Results": "6 实验结果",
    "7 Conclusion": "7 结论",
}

# 精选关键英文句子的高质量标准中文对照，用于开箱即用演示双向句子同步高光
ATTENTION_SENTENCE_ZH_SNIPPETS = [
    ("provided proper attribution is provided", "在提供适当署名的情况下，Google 特此授予许可，允许复制本文中的表格和图表，仅用于新闻或学术作品。"),
    ("attention is all you need", "注意力机制就是你所需要的一切"),
    ("dominant sequence transduction models", "主流的序列转换模型基于复杂的循环或卷积神经网络，包含一个编码器和一个解码器。"),
    ("best performing models also connect", "表现最好的模型还通过注意力机制连接编码器和解码器。"),
    ("propose a new simple network architecture", "我们提出了一种全新的简单网络架构——Transformer，完全基于注意力机制，彻底摒弃了循环和卷积。"),
    ("experiments on two machine translation tasks", "在两个机器翻译任务上的实验表明，这些模型在质量上更优，同时更具并行性，且训练所需时间显著减少。"),
    ("achieves 28.4 bleu on the wmt 2014", "我们的模型在 WMT 2014 英德翻译任务上达到了 28.4 BLEU，比现有最佳结果（包括集成模型）提高了超过 2 个 BLEU。"),
    ("wmt 2014 english-to-french", "在 WMT 2014 英法翻译任务上，我们的模型在 8 块 GPU 上训练 3.5 天后，创下了单模型 41.8 的新最优 BLEU 分数，训练开销仅为文献中最佳模型的一小部分。"),
    ("transformer generalizes well to other tasks", "我们表明，Transformer 可以很好地泛化到其他任务，成功将其应用于大规模和有限训练数据下的英语成分句法分析。"),
    ("equal contribution", "∗同等贡献。"),
    ("listing order is random", "作者排序为随机排列。"),
    ("jakob proposed replacing rnns", "Jakob 提议用自注意力替代 RNN，并开启了评估这一想法的努力。"),
    ("ashish, with illia, designed", "Ashish 与 Illia 共同设计并实现了第一批 Transformer 模型，并深度参与了这项工作的各个方面。"),
    ("noam proposed scaled dot-product attention", "Noam 提出了缩放点积注意力、多头注意力以及无参数位置表示，并几乎参与了所有细节的打磨。"),
    ("niki designed, implemented, tuned", "Niki 设计、实现、调优并评估了大量模型变体，主导了我们最初的代码库与 tensor2tensor 建设。"),
    ("llion also experimented with novel model variants", "Llion 也实验了新的模型变体，负责初始代码库以及高效推理与可视化。"),
    ("lukasz and aidan spent countless long days", "Lukasz 和 Aidan 花费了无数个日夜设计并实现 tensor2tensor 的各个部分，替换了早期代码库，极大提升了实验效果。"),
    ("work performed while at google brain", "†工作完成于 Google Brain 期间。"),
    ("work performed while at google research", "‡工作完成于 Google Research 期间。"),
    ("31st conference on neural information processing", "第 31 届神经信息处理系统大会（NIPS 2017），美国加州长滩。"),
    ("figure 1: the transformer - model architecture", "图 1：Transformer —— 模型架构。"),
    ("the transformer follows this overall architecture", "Transformer 遵循这一整体架构，在编码器和解码器中分别采用堆叠的自注意力层和逐位置全连接层，如图 1 的左半部分与右半部分所示。"),
    ("recurrent neural networks", "循环神经网络，特别是长短期记忆网络（LSTM）和门控循环单元，已被牢固确立为序列建模和转导问题（如语言建模和机器翻译）中的最先进方法。"),
    ("recurrent models typically factor computation", "循环模型通常沿着输入和输出序列的符号位置进行因子分解计算。"),
    ("inherently sequential nature precludes parallelization", "这种固有的顺序性质阻碍了训练样本内部的并行化，而在更长的序列长度下这一点变得至关重要，因为内存限制限制了跨样本的批处理。"),
    ("attention mechanisms have become an integral part", "注意力机制已成为各种序列建模和转导模型中不可或缺的组成部分，使模型能够对输入或输出序列中任意距离的依赖关系进行建模。"),
    ("in this work we propose the transformer", "在这项工作中，我们提出了 Transformer，一种摒弃循环结构、完全依赖注意力机制来刻画输入与输出之间全局依赖关系的模型架构。"),
    ("goal of reducing sequential computation", "减少顺序计算的努力也构成了 Extended Neural GPU、ByteNet 和 ConvS2S 的基础，这些模型均使用卷积神经网络作为基本构建块。"),
    ("most competitive neural sequence transduction models", "最具竞争力的神经序列转导模型都具有编码器-解码器结构。"),
    ("encoder maps an input sequence", "编码器将符号表示的输入序列 (x₁, …, xₙ) 映射为一个连续表示序列 z = (z₁, …, zₙ)。"),
    ("given z, the decoder then generates", "给定 z，解码器随后逐个符号自回归地生成输出序列 (y₁, …, yₘ)。"),
    ("attention function can be described", "注意力函数可以描述为将一个查询（query）和一组键值对（key-value pairs）映射到输出，其中查询、键、值和输出都是向量。"),
    ("output is computed as a weighted sum", "输出计算为值的加权和，其中分配给每个值的权重由查询与对应键的兼容函数计算得到。"),
    ("call our particular attention", "我们将这种特殊的注意力机制称为「缩放点积注意力」（Scaled Dot-Product Attention）。"),
    ("input consists of queries and keys", "输入由维度为 d_k 的查询和键以及维度为 d_v 的值组成。"),
    ("compute the dot products of the query", "我们计算查询与所有键的点积，将每个点积除以 √d_k，然后应用 softmax 函数以获得值的权重。"),
    ("two most commonly used attention functions", "两种最常用的注意力函数是加性注意力（additive attention）和点积（乘性）注意力。"),
    ("instead of performing a single attention function", "与其使用 d_model 维的键、值和查询执行单一注意力函数，我们发现将查询、键和值分别用不同的、学到的线性投影投影 h 次到 d_k、d_k 和 d_v 维是有益的。"),
]


def _create_non_arxiv_two_col_pdf(pdf_path: Path) -> None:
    """构造一篇非 arXiv 标准双栏学术测试论文，含跨栏断句、三线表与参考文献。"""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)

    page.insert_text((52, 62), "Cross-Column Layout Inference for Bilingual", fontsize=15.5, fontname="helv")
    page.insert_text((52, 82), "Scholarly PDF Reading", fontsize=15.5, fontname="helv")
    page.insert_text((52, 104), "FloeScholar Research Team, Research Systems Lab  |  IEEE Access 2026", fontsize=9.5, fontname="helv")

    page.insert_text((45, 138), "Abstract", fontsize=11.5, fontname="helv")
    abs_lines = [
        "Modern academic papers frequently adopt dense",
        "two-column layouts with inline equations and",
        "wide tables. Traditional translators break sen-",
        "tences across columns or skip figure alignment.",
        "We present a unified sentence-level alignment",
        "pipeline for local non-arXiv PDF documents.",
    ]
    y = 156
    for ln in abs_lines:
        page.insert_text((45, y), ln, fontsize=9.8, fontname="helv")
        y += 14

    page.insert_text((45, 255), "1 Methodology", fontsize=11.5, fontname="helv")
    m_lines = [
        "Our layout engine detects reading order via",
        "XY-Cut projection and merges hyphenated tokens",
        "across column boundaries. In Eq. (1), the syn-",
    ]
    y = 274
    for ln in m_lines:
        page.insert_text((45, y), ln, fontsize=9.8, fontname="helv")
        y += 14

    # 右栏续接左栏跨栏断句
    r_lines = [
        "chronized highlight score is computed between",
        "source bounding boxes and target sentences.",
        "Table 1 reports alignment accuracy on 500 PDFs.",
    ]
    y = 138
    for ln in r_lines:
        page.insert_text((312, y), ln, fontsize=9.8, fontname="helv")
        y += 14

    # 绘制一个真实三线表区域供 PyMuPDF find_tables 检测
    page.insert_text((312, 200), "Table 1: Parsing accuracy across document types.", fontsize=9.2, fontname="helv")
    tx0, ty0, tx1, ty1 = 312, 212, 550, 276
    page.draw_rect(fitz.Rect(tx0, ty0, tx1, ty1), width=0.8)
    for ry in [232, 254]:
        page.draw_line((tx0, ry), (tx1, ry), width=0.6)
    for cx in [415, 485]:
        page.draw_line((cx, ty0), (cx, ty1), width=0.6)

    rows = [
        ("Document Type", "Merge F1", "Latency"),
        ("IEEE Two-Column", "98.4%", "0.42s"),
        ("Elsevier Journal", "97.9%", "0.39s"),
    ]
    for r_i, row in enumerate(rows):
        yy = ty0 + 14 + r_i * 22
        page.insert_text((tx0 + 6, yy), row[0], fontsize=8.8, fontname="helv")
        page.insert_text((422, yy), row[1], fontsize=8.8, fontname="helv")
        page.insert_text((492, yy), row[2], fontsize=8.8, fontname="helv")

    page.insert_text((312, 315), "References", fontsize=11.5, fontname="helv")
    page.insert_text((312, 334), "[1] Lo K. et al. The Semantic Reader Project. 2023.", fontsize=8.8, fontname="helv")
    page.insert_text((312, 350), "[2] Vaswani A. et al. Attention Is All You Need. 2017.", fontsize=8.8, fontname="helv")

    doc.save(str(pdf_path))
    doc.close()


async def seed_if_empty() -> None:
    init_db()
    with db_session() as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        if cnt > 0:
            print(f"Library already has {cnt} paper(s), skipping seed.")
            return

    # 1. 创建示例文件夹树
    now = utc_now_iso()
    f_dl = str(uuid.uuid4())[:10]
    f_tf = str(uuid.uuid4())[:10]
    f_eval = str(uuid.uuid4())[:10]
    with db_session() as conn:
        conn.execute(
            "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES (?, ?, NULL, ?, 1, ?)",
            (f_dl, "深度学习", "#3b82f6", now),
        )
        conn.execute(
            "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES (?, ?, ?, ?, 2, ?)",
            (f_tf, "Transformer 架构", f_dl, "#2dd4bf", now),
        )
        conn.execute(
            "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES (?, ?, NULL, ?, 3, ?)",
            (f_eval, "方法论与评测", "#f59e0b", now),
        )

    # 2. 导入经典论文 Attention Is All You Need
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        attn_pdf = tmp_dir / "1706.03762.pdf"
        downloaded = False
        try:
            async with httpx.AsyncClient(timeout=35.0, follow_redirects=True) as client:
                r = await client.get("https://arxiv.org/pdf/1706.03762.pdf")
                if r.status_code == 200 and b"%PDF" in r.content[:1024]:
                    attn_pdf.write_bytes(r.content)
                    downloaded = True
        except Exception as exc:
            print("Download arXiv failed, fallback:", exc)

        if downloaded:
            paper1 = await import_pdf_file_core(
                attn_pdf,
                folder_id=f_tf,
                preset_meta={
                    "title": "Attention Is All You Need",
                    "authors": ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit", "Llion Jones", "Aidan N. Gomez", "Łukasz Kaiser", "Illia Polosukhin"],
                    "year": 2017,
                    "venue": "NeurIPS 2017",
                    "arxiv_id": "1706.03762",
                    "source": "ARXIV",
                },
            )
            pid1 = paper1["id"]

            # 写入预设三句话摘要、章节中文标题与经典句子对照，保障离线初次体验直接亮眼
            summary_obj = {
                "sentences": [
                    "提出一种完全基于注意力机制的序列转换架构 Transformer，去掉循环与卷积结构，用于机器翻译等编码器-解码器任务。",
                    "核心是堆叠六层的编码器和解码器，每层由多头缩放点积注意力与逐位置前馈网络组成；在 WMT 2014 英德任务上取得 28.4 BLEU，英法单模型达 41.8 BLEU，且八块 GPU 训练仅约三天半。",
                    "代价与边界也明确：自注意力对序列长度是二次复杂度，长序列成本高；注意力加权平均会降低有效分辨率，需靠多头缓解；实验仅覆盖机器翻译与句法分析，超长模态输入当时尚未验证。",
                ],
                "model": "preset-demo",
            }

            with db_session() as conn:
                conn.execute(
                    "UPDATE papers SET title_zh = ?, read_status = 'reading', read_progress = 33, is_pinned = 1, summary_json = ? WHERE id = ?",
                    ("注意力机制就是你所需要的一切", json.dumps(summary_obj, ensure_ascii=False), pid1),
                )
                # 补全标签
                for tname in ["LLM", "Transformers"]:
                    tid = str(uuid.uuid4())[:10]
                    conn.execute("INSERT OR IGNORE INTO tags (id, name) VALUES (?, ?)", (tid, tname))
                    trow = conn.execute("SELECT id FROM tags WHERE name = ?", (tname,)).fetchone()
                    conn.execute("INSERT OR IGNORE INTO paper_tags (paper_id, tag_id) VALUES (?, ?)", (pid1, trow["id"]))

                # 翻译章节名
                secs = conn.execute("SELECT id, title_en, block_id FROM sections WHERE paper_id = ?", (pid1,)).fetchall()
                for s in secs:
                    low = s["title_en"].lower()
                    matched_zh = ""
                    for k, v in ATTENTION_FALLBACK_ZH.items():
                        if k.lower() in low:
                            matched_zh = v
                            break
                    if matched_zh:
                        conn.execute("UPDATE sections SET title_zh = ? WHERE id = ?", (matched_zh, s["id"]))
                        conn.execute("UPDATE blocks SET text_zh = ? WHERE id = ?", (matched_zh, s["block_id"]))
                        conn.execute("UPDATE sentences SET text_zh = ? WHERE block_id = ?", (matched_zh, s["block_id"]))

                # 为经典句子注入高质量示例译文，其余句子在点击翻译时可由本地 Ollama/云端模型补齐
                sents = conn.execute("SELECT id, block_id, text_en FROM sentences WHERE paper_id = ?", (pid1,)).fetchall()
                matched_blocks: dict[str, list[str]] = {}
                for sr in sents:
                    low_en = sr["text_en"].lower()
                    for key_frag, zh_val in ATTENTION_SENTENCE_ZH_SNIPPETS:
                        if key_frag in low_en:
                            conn.execute("UPDATE sentences SET text_zh = ? WHERE id = ?", (zh_val, sr["id"]))
                            matched_blocks.setdefault(sr["block_id"], []).append(zh_val)
                            break
                for bid, parts in matched_blocks.items():
                    conn.execute("UPDATE blocks SET text_zh = ? WHERE id = ?", (" ".join(parts), bid))
                done_cnt = conn.execute("SELECT COUNT(*) FROM blocks WHERE paper_id = ? AND text_zh != ''", (pid1,)).fetchone()[0]
                conn.execute("UPDATE papers SET translated_blocks = ?, translation_status = 'partial' WHERE id = ?", (done_cnt, pid1))

            print(f"Seeded arXiv paper: {pid1} ({paper1['title']})")

        # 3. 导入非 arXiv 双栏测试论文
        non_arxiv_pdf = tmp_dir / "cross_column_layout.pdf"
        _create_non_arxiv_two_col_pdf(non_arxiv_pdf)
        paper2 = await import_pdf_file_core(
            non_arxiv_pdf,
            folder_id=f_eval,
            preset_meta={
                "title": "Cross-Column Layout Inference for Bilingual Scholarly PDF Reading",
                "authors": ["FloeScholar Research Team"],
                "year": 2026,
                "venue": "IEEE Access",
                "source": "PDF",
            },
        )
        pid2 = paper2["id"]
        with db_session() as conn:
            t_id = str(uuid.uuid4())[:10]
            conn.execute("INSERT OR IGNORE INTO tags (id, name) VALUES (?, ?)", (t_id, "PDF-Layout"))
            trow = conn.execute("SELECT id FROM tags WHERE name = ?", ("PDF-Layout",)).fetchone()
            conn.execute("INSERT OR IGNORE INTO paper_tags (paper_id, tag_id) VALUES (?, ?)", (pid2, trow["id"]))

            # 预填中文译文与逐格译表
            zh_map = {
                "abstract": "摘要",
                "1 methodology": "1 方法论",
                "modern academic papers frequently": "现代学术论文通常采用带有行内公式和宽幅表格的密集双栏排版。",
                "traditional translators break": "传统的翻译器往往会在跨栏处截断句子或破坏图表对齐。",
                "we present a unified sentence-level": "我们提出了一套面向本地非 arXiv PDF 文档的统一句子级对齐流水线。",
                "our layout engine detects": "我们的版面引擎通过 XY-Cut 投影检测阅读顺序，并跨栏合并连字符断词。",
                "synchronized highlight score": "在式 (1) 中，系统在原版包围盒与目标译句之间计算同步高光对齐。",
                "table 1 reports alignment": "表 1 展示了在 500 篇学术 PDF 上的对齐准确率。",
            }
            sents2 = conn.execute("SELECT id, block_id, text_en FROM sentences WHERE paper_id = ?", (pid2,)).fetchall()
            blk_acc: dict[str, list[str]] = {}
            for sr in sents2:
                low = sr["text_en"].lower()
                for k, v in zh_map.items():
                    if k in low:
                        conn.execute("UPDATE sentences SET text_zh = ? WHERE id = ?", (v, sr["id"]))
                        blk_acc.setdefault(sr["block_id"], []).append(v)
                        break
            for bid, parts in blk_acc.items():
                conn.execute("UPDATE blocks SET text_zh = ? WHERE id = ?", (" ".join(parts), bid))
            # 翻译表 1 单元格
            t_blocks = conn.execute("SELECT id, table_json FROM blocks WHERE paper_id = ? AND block_type = 'table'", (pid2,)).fetchall()
            for tb in t_blocks:
                if tb["table_json"]:
                    tdata = json.loads(tb["table_json"])
                    tdata["rows_zh"] = [
                        ["文档类型", "拼段 F1", "耗时"],
                        ["IEEE 双栏论文", "98.4%", "0.42s"],
                        ["Elsevier 期刊", "97.9%", "0.39s"],
                    ]
                    conn.execute("UPDATE blocks SET table_json = ?, text_zh = '表 1 双栏拼段评测' WHERE id = ?", (json.dumps(tdata, ensure_ascii=False), tb["id"]))
            conn.execute("UPDATE papers SET translation_status = 'done', translated_blocks = total_translatable_blocks WHERE id = ?", (pid2,))

        print(f"Seeded non-arXiv two-column paper: {pid2}")


if __name__ == "__main__":
    asyncio.run(seed_if_empty())
