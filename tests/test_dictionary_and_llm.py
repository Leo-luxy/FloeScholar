"""集成测试：离线词典（学术词库+macOS DCS 安全调用）、句子级翻译 JSON 容错与设置探测。"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend.routers.dictionary import lookup_offline_word
from backend.services.translator_service import parse_sentence_translation_json


class TestDictionaryAndLLM(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["PAPERLIST_DATA_DIR"] = self._tmp.name
        from backend.db import init_db
        from backend.main import app

        init_db()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        os.environ.pop("PAPERLIST_DATA_DIR", None)
        self._tmp.cleanup()

    def test_offline_dictionary_stress_and_lemmatization(self) -> None:
        # 测试学术词汇词形还原
        res1 = lookup_offline_word("transformers")
        self.assertTrue(res1["found"])
        self.assertEqual(res1["lemma"], "transformer")
        self.assertIn("变换器", res1["meaning"])

        res2 = lookup_offline_word("embeddings")
        self.assertTrue(res2["found"])
        self.assertEqual(res2["lemma"], "embedding")

        # 测试多词学术短语与词组拆解离线查询
        res_phrase = lookup_offline_word("multi-head attention")
        self.assertTrue(res_phrase["found"])
        self.assertIn("多头注意力", res_phrase["meaning"])

        res_split_phrase = lookup_offline_word("residual gradient")
        self.assertTrue(res_split_phrase["found"])
        self.assertTrue(len(res_split_phrase.get("parts", [])) >= 2)

        # 连续查询 200 次验证 CFRelease 无泄漏/无段错误
        for w in ["attention", "architecture", "parallelization", "gradient"] * 50:
            r = lookup_offline_word(w)
            self.assertTrue(r["found"])

        # HTTP 接口查询（检查精简按词性分行 entries 字段）
        api_res = self.client.get("/api/dictionary?word=attention")
        self.assertEqual(api_res.status_code, 200)
        d_json = api_res.json()
        self.assertTrue(d_json["found"])
        self.assertTrue(isinstance(d_json.get("entries"), list) and len(d_json["entries"]) >= 1)
        for ent in d_json["entries"]:
            self.assertNotIn("•", ent["meaning"])
            self.assertNotIn("▸", ent["meaning"])

    def test_sentence_json_translation_parser_fault_tolerance(self) -> None:
        expected = [{"sid": "b1_s0", "en": "A"}, {"sid": "b1_s1", "en": "B"}]
        fenced_output = '```json\n{"translations": [{"sid": "b1_s0", "zh": "甲"}, {"sid": "b1_s1", "zh": "乙"}]}\n```'
        parsed = parse_sentence_translation_json(fenced_output, expected)
        self.assertEqual(parsed, {"b1_s0": "甲", "b1_s1": "乙"})

    def test_settings_and_local_ollama_detect(self) -> None:
        r_get = self.client.get("/api/settings")
        self.assertEqual(r_get.status_code, 200)
        data = r_get.json()
        self.assertEqual(len(data["providers"]), 6)
        self.assertEqual(len(data["personas"]), 4)
        self.assertFalse(data["general"]["enable_dynamic_highlight"])
        self.assertEqual(data["general"]["glass_opacity"], 52)
        self.assertIn("total_tokens", data["usage"])
        self.assertNotIn("total_cost_usd", data["usage"])

        # 验证玻璃透明度持久化写入与回读
        next_gen = {**data["general"], "glass_opacity": 28}
        r_put = self.client.put("/api/settings/general", json={"value": next_gen})
        self.assertEqual(r_put.status_code, 200)
        self.assertEqual(self.client.get("/api/settings").json()["general"]["glass_opacity"], 28)

        r_detect = self.client.post("/api/settings/detect-local")
        self.assertEqual(r_detect.status_code, 200)
        self.assertTrue(r_detect.json()["ok"])

    def test_quick_ask_and_career_stats(self) -> None:
        from backend.db import db_session, utc_now_iso

        now = utc_now_iso()
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO papers (id, title, title_zh, authors, year, venue, abstract, pdf_path, page_count, read_status, read_progress, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'read', 100.0, ?)
                """,
                (
                    "p_stat_1",
                    "Attention Is All You Need",
                    "注意力机制就是你所需要的一切",
                    '["Ashish Vaswani"]',
                    2017,
                    "NeurIPS",
                    "Transformer architecture relies entirely on self-attention mechanisms.",
                    "/tmp/fake.pdf",
                    15,
                    now,
                ),
            )
            conn.execute("INSERT OR IGNORE INTO tags (id, name) VALUES ('t1', 'Transformer')")
            conn.execute("INSERT OR IGNORE INTO paper_tags (paper_id, tag_id) VALUES ('p_stat_1', 't1')")

        # 验证心跳与阅读生涯统计接口
        hb = self.client.post("/api/stats/heartbeat", json={"paper_id": "p_stat_1", "delta_sec": 30, "current_page": 3})
        self.assertEqual(hb.status_code, 200)
        self.assertTrue(hb.json()["ok"])
        self.assertGreaterEqual(hb.json()["today_duration_sec"], 30)

        career = self.client.get("/api/stats/career")
        self.assertEqual(career.status_code, 200)
        c_data = career.json()
        self.assertEqual(c_data["overview"]["completed_papers"], 1)
        self.assertGreaterEqual(c_data["overview"]["total_duration_sec"], 30)
        self.assertGreaterEqual(len(c_data["heatmap"]), 360)
        self.assertTrue(any(kw["text"] == "Transformer" for kw in c_data["keyword_cloud"]))

        # 验证 /api/ai/quick-ask 感知馆藏且不再返回 HTTP 500
        with (
            patch(
                "backend.routers.chat.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "mock", "model": "mock-gpt", "base_url": "http://127.0.0.1:1/v1", "api_key": "k"}),
            ),
            patch(
                "backend.services.llm_gateway.chat_completion",
                new=AsyncMock(return_value={"content": "推荐阅读《Attention Is All You Need》。", "reasoning": "", "prompt_tokens": 50, "completion_tokens": 12}),
            ),
        ):
            qa_res = self.client.post("/api/ai/quick-ask", json={"query": "在文档库里推荐一篇 transformer 论文"})
            self.assertEqual(qa_res.status_code, 200)
            self.assertIn("Attention Is All You Need", qa_res.json()["answer"])

        # 验证删除高亮后，生涯统计累计高亮数仍保持保留
        hl_add = self.client.post(
            "/api/papers/p_stat_1/highlights",
            json={"block_id": "b1", "sentence_id": "s1", "page_num": 1, "rects": [], "selected_text": "self-attention", "color": "amber"},
        )
        self.assertEqual(hl_add.status_code, 200)
        hl_id = hl_add.json()["highlight"]["id"]
        self.client.delete(f"/api/highlights/{hl_id}")
        c_after_del = self.client.get("/api/stats/career").json()
        self.assertGreaterEqual(c_after_del["overview"]["total_highlights"], 1)
        self.assertGreaterEqual(c_after_del["overview"]["total_ai_questions"], 1)
        self.assertIn("keyword_graph", c_after_del)
        self.assertIn("rhythm_14d_summary", c_after_del)

    def test_custom_persona_global_rules_and_auto_organize(self) -> None:
        from backend.db import db_session, init_db, utc_now_iso
        from backend.services.llm_gateway import get_global_ai_rules_prefix

        # 1. 保存全局 AI 规则与自定义第 5 种讲解风格，二次 init_db 不得覆盖
        r_rules = self.client.put("/api/settings/global_ai_rules", json={"value": "始终先给结论，再用表格对比差异"})
        self.assertEqual(r_rules.status_code, 200)
        cur_personas = self.client.get("/api/settings").json()["personas"]
        cur_personas.append({
            "id": "custom_reviewer",
            "name": "顶会审稿视角",
            "description": "指出实验漏洞与假设边界",
            "system_prompt": "站在 NeurIPS 审稿人角度锐评方法与实验。",
        })
        r_per = self.client.put("/api/settings/personas", json={"value": cur_personas})
        self.assertEqual(r_per.status_code, 200)
        init_db()
        reloaded = self.client.get("/api/settings").json()
        self.assertEqual(len(reloaded["personas"]), 5)
        self.assertIn("始终先给结论", get_global_ai_rules_prefix())

        # 2. 验证未分类 AI 自动归类（新建子文件夹并移动未分类文献）
        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, pdf_path, created_at) VALUES ('p_uncls', 'Vision Transformer Survey', '/tmp/v.pdf', ?)",
                (utc_now_iso(),),
            )
            conn.execute(
                "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES ('f_root', '深度学习', NULL, '#3b82f6', 1, ?)",
                (utc_now_iso(),),
            )

        plan_json = json.dumps({
            "new_folders": [{"temp_id": "new_cv", "name": "视觉架构", "parent_folder_id": "f_root", "color": "#2dd4bf"}],
            "assignments": [{"paper_id": "p_uncls", "target_folder_id": "new_cv", "reason": "视觉 Transformer 综述"}],
        }, ensure_ascii=False)
        with (
            patch(
                "backend.routers.library.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "mock", "model": "mock-gpt", "base_url": "http://127.0.0.1:1/v1", "api_key": "k"}),
            ),
            patch(
                "backend.routers.library.chat_completion",
                new=AsyncMock(return_value={"content": plan_json, "reasoning": "", "prompt_tokens": 20, "completion_tokens": 20}),
            ),
        ):
            preview = self.client.post("/api/library/auto-organize", json={"dry_run": True})
            self.assertEqual(preview.status_code, 200)
            p_data = preview.json()
            self.assertEqual(len(p_data["new_folders"]), 1)
            applied = self.client.post(
                "/api/library/auto-organize",
                json={"dry_run": False, "plan": {"new_folders": p_data["new_folders"], "assignments": p_data["assignments"]}},
            )
            self.assertEqual(applied.status_code, 200)
            self.assertEqual(applied.json()["created_folders"], 1)
            self.assertEqual(applied.json()["moved_papers"], 1)

        folders_after = self.client.get("/api/folders").json()["folders"]
        sub = next((f for f in folders_after if f["name"] == "视觉架构"), None)
        self.assertIsNotNone(sub)
        self.assertEqual(sub["parent_id"], "f_root")
        self.assertEqual(sub["paper_count"], 1)

    def test_translate_sentence_batch_fallback_fills_every_sentence(self) -> None:
        from backend.services.translator_service import translate_sentence_batch

        items = [{"sid": "s1", "en": "First sentence."}, {"sid": "s2", "en": "Second sentence."}]
        mock_cfg = {"id": "m", "model": "m1", "base_url": "http://127.0.0.1:1/v1", "api_key": "k", "is_local": True}
        # 模拟首轮与 JSON 重试均漏掉 s2，验证纯文本逐句兜底把 s2 补全
        calls = [
            {"content": json.dumps({"translations": [{"sid": "s1", "zh": "第一句。"}]}), "reasoning": "", "prompt_tokens": 10, "completion_tokens": 5},
            {"content": "invalid json", "reasoning": "", "prompt_tokens": 10, "completion_tokens": 5},
            {"content": "第二句。", "reasoning": "", "prompt_tokens": 10, "completion_tokens": 5},
        ]
        with patch("backend.services.translator_service.chat_completion", new=AsyncMock(side_effect=calls)):
            out = asyncio.run(translate_sentence_batch(mock_cfg, items, {}))
        self.assertEqual(out["s1"], "第一句。")
        self.assertEqual(out["s2"], "第二句。")

    def test_generate_ai_notes_empty_guard_and_rich_write(self) -> None:
        from pathlib import Path
        from backend.db import db_session, utc_now_iso

        md_file = Path(self._tmp.name) / "note_guard.md"
        original_md = "# Guard Paper\n\n<!-- PAPERLIST_AI_NOTES_START -->\n## AI · 阅读笔记\n\n原有珍贵笔记\n<!-- PAPERLIST_AI_NOTES_END -->\n"
        md_file.write_text(original_md, encoding="utf-8")

        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, abstract, pdf_path, note_md_path, created_at) VALUES ('p_note', 'Guard Paper', 'Abstract', '/tmp/g.pdf', ?, ?)",
                (str(md_file), utc_now_iso()),
            )

        # 1. 模拟推理模型两次均返回空 content：接口必须返回 502 且原 .md 内容不得被清空
        with (
            patch(
                "backend.routers.notes.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "mock", "model": "deepseek-flash", "base_url": "http://127.0.0.1:1/v1", "api_key": "k"}),
            ),
            patch(
                "backend.routers.notes.chat_completion",
                new=AsyncMock(return_value={"content": "", "reasoning": "thinking only...", "prompt_tokens": 100, "completion_tokens": 2600}),
            ),
        ):
            r_fail = self.client.post("/api/papers/p_note/notes/generate-ai")
            self.assertEqual(r_fail.status_code, 502)
            self.assertIn("原有珍贵笔记", md_file.read_text(encoding="utf-8"))

        # 2. 模拟正常返回含公式、表格、//api/ 插图与内联 SVG 的笔记：正常写入并规范化路径
        rich_note = "1. **Core Problem**\n\n$E=mc^2$\n\n![Architecture](//api/papers/p_note/assets/p3_fig0.png)\n\n| 模型 | BLEU |\n|---|---|\n| Transformer | 28.4 |\n\n```svg\n<svg viewBox=\"0 0 200 60\" xmlns=\"http://www.w3.org/2000/svg\"><rect width=\"80\" height=\"30\"/></svg>\n```"
        with (
            patch(
                "backend.routers.notes.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "mock", "model": "deepseek-flash", "base_url": "http://127.0.0.1:1/v1", "api_key": "k"}),
            ),
            patch(
                "backend.routers.notes.chat_completion",
                new=AsyncMock(return_value={"content": rich_note, "reasoning": "", "prompt_tokens": 120, "completion_tokens": 180}),
            ),
        ):
            r_ok = self.client.post("/api/papers/p_note/notes/generate-ai")
            self.assertEqual(r_ok.status_code, 200)
            data = r_ok.json()
            self.assertIn("Transformer", data["ai_note"])
            self.assertIn("](/api/papers/p_note/figures/p3_fig0.png)", data["ai_note"])
            self.assertIn("```svg", md_file.read_text(encoding="utf-8"))

    def test_note_entries_chunk_append_parse_and_delete(self) -> None:
        from pathlib import Path
        from backend.db import db_session, utc_now_iso

        md_file = Path(self._tmp.name) / "chunk_notes.md"
        # 预置兼容历史格式与新格式
        md_file.write_text(
            "# Chunk Paper\n\n> 本地文献笔记 · PaperList\n\n"
            "<!-- PAPERLIST_AI_CHAT_NOTES_START -->\n## 对话沉淀与概念辨析\n\n"
            "### 历史概念 A\n\n历史解释内容 A。\n"
            "<!-- PAPERLIST_AI_CHAT_NOTES_END -->\n",
            encoding="utf-8",
        )
        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, pdf_path, note_md_path, created_at) VALUES ('p_chunk', 'Chunk Paper', '/tmp/c.pdf', ?, ?)",
                (str(md_file), utc_now_iso()),
            )

        # 追加两次笔记 -> 共有 3 个独立分块（1 历史 + 2 新增）
        r1 = self.client.post("/api/papers/p_chunk/notes/append", json={"title": "新增结论 B", "content": "公式 $a=b$"})
        r2 = self.client.post("/api/papers/p_chunk/notes/append", json={"title": "新增辨析 C", "content": "核心区分点"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)

        g = self.client.get("/api/papers/p_chunk/notes").json()
        entries = g["note_entries"]
        self.assertEqual(len(entries), 3)
        self.assertEqual([e["title"] for e in entries], ["历史概念 A", "新增结论 B", "新增辨析 C"])

        # 删除中间一条（新增结论 B），另外两条完好保留
        del_b = self.client.delete(f"/api/papers/p_chunk/notes/entries/{entries[1]['id']}")
        self.assertEqual(del_b.status_code, 200)
        rem = del_b.json()["note_entries"]
        self.assertEqual([e["title"] for e in rem], ["历史概念 A", "新增辨析 C"])

    def test_title_similarity_guard_and_pdf_frontmatter_rejects_source(self) -> None:
        from pathlib import Path
        import fitz
        from backend.services.metadata_enricher import compute_title_similarity, enrich_metadata_from_openalex
        from backend.services.pdf_layout_engine import extract_pdf_frontmatter, is_junk_title

        self.assertTrue(is_junk_title("source"))
        self.assertTrue(is_junk_title("Microsoft Word - demo.docx"))
        self.assertFalse(is_junk_title("基于决策视角的绿色投资者机制研究"))

        # 相似度严格拦截无关日文错配
        sim_bad = compute_title_similarity(
            "企业环境治理影响绿色投资者的机制与效应研究",
            "日本・中国・台湾・香港・韓国の常用漢字と漢字コード",
        )
        self.assertLess(sim_bad, 0.35)
        sim_good = compute_title_similarity(
            "Attention Is All You Need",
            "Attention is all you need",
        )
        self.assertGreaterEqual(sim_good, 0.99)

        # 生成名为 source.pdf 但首页含有大字中文论文标题的真实 PDF，验证抽取真实标题而非 source
        source_pdf = Path(self._tmp.name) / "source.pdf"
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 110), "Corporate Governance and Green Investors", fontsize=20)
        page.insert_text((72, 150), "John Doe, Jane Smith", fontsize=11)
        page.insert_text((72, 220), "Abstract: This paper studies corporate governance.", fontsize=10)
        doc.set_metadata({"title": "source"})
        doc.save(str(source_pdf))
        doc.close()

        fm = extract_pdf_frontmatter(source_pdf)
        self.assertEqual(fm["title"], "Corporate Governance and Green Investors")

    def test_masthead_filtering_grounding_and_title_sync(self) -> None:
        from pathlib import Path
        from backend.db import db_session, utc_now_iso
        from backend.services.metadata_enricher import is_title_grounded_in_pdf
        from backend.services.pdf_layout_engine import is_journal_masthead_or_banner, is_junk_title

        self.assertTrue(is_journal_masthead_or_banner("金融研究", y0=0.05))
        self.assertTrue(is_journal_masthead_or_banner("管　理　科　学　学　报", y0=0.08))
        self.assertTrue(is_journal_masthead_or_banner("Journal of Empirical Finance", y0=0.06))
        self.assertTrue(is_junk_title("金融研究"))
        self.assertFalse(is_junk_title("投资者关注与市场反应——来自中国证券交易所交易公开信息的自然实验"))

        # 内容接地校验：拦截明显和文章正文对不上的错配标题
        sample_fm = (
            "投资者关注与市场反应\n———来自中国证券交易所交易公开信息的自然实验\n"
            "摘 要：涨停的股票能否被交易公开信息披露取决于收益率排名中的随机因素。"
            "实证结果显示交易公开信息披露使股票受到投资者更多的关注。\n"
            "关键词：投资者关注；市场反应；交易公开信息"
        )
        self.assertTrue(is_title_grounded_in_pdf("投资者关注与市场反应——来自中国证券交易所交易公开信息的自然实验", sample_fm))
        self.assertFalse(is_title_grounded_in_pdf("货币政策、投资者情绪与中国股票市场波动性:理论与实证", sample_fm))

        # 验证 PATCH 更新标题同步修改 sections 首行与 .md 笔记一级标题
        md_file = Path(self._tmp.name) / "sync_title.md"
        md_file.write_text("# 错误旧标题\n\n> 本地文献笔记 · PaperList\n", encoding="utf-8")
        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, pdf_path, note_md_path, created_at) VALUES ('p_sync', '错误旧标题', '/tmp/s.pdf', ?, ?)",
                (str(md_file), utc_now_iso()),
            )
            conn.execute(
                "INSERT INTO sections (id, paper_id, level, number_label, title_en, title_zh, page_num, block_id, order_index) "
                "VALUES ('sec0', 'p_sync', 1, '', '错误旧标题', '旧译名', 1, 'b0', 0)"
            )

        res = self.client.patch("/api/papers/p_sync", json={"title": "修正后的真实标题"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["paper"]["title"], "修正后的真实标题")
        self.assertTrue(md_file.read_text(encoding="utf-8").startswith("# 修正后的真实标题"))
        with db_session() as conn:
            sec = conn.execute("SELECT title_en, title_zh FROM sections WHERE id = 'sec0'").fetchone()
            self.assertEqual(sec["title_en"], "修正后的真实标题")
            self.assertEqual(sec["title_zh"], "")

    def test_two_level_auto_organize_reparent_and_tags(self) -> None:
        from unittest.mock import AsyncMock, patch
        from backend.db import db_session, utc_now_iso

        with db_session() as conn:
            now = utc_now_iso()
            conn.execute(
                "INSERT INTO folders (id, name, parent_id, color, sort_order, created_at) VALUES ('f_flat', '行为金融', NULL, '#3b82f6', 1, ?)",
                (now,),
            )
            conn.execute(
                "INSERT INTO papers (id, title, pdf_path, created_at) VALUES ('p_fin1', 'Attention and Stock Returns', '/tmp/f1.pdf', ?)",
                (now,),
            )
            conn.execute("INSERT INTO paper_folders (paper_id, folder_id) VALUES ('p_fin1', 'f_flat')")

        fake_plan = json.dumps(
            {
                "new_folders": [
                    {"temp_id": "macro_fin", "name": "金融与经济学", "parent_folder_id": None, "color": "#3b82f6"},
                ],
                "reparent_folders": [
                    {"folder_id": "f_flat", "parent_folder_id": "macro_fin"},
                ],
                "assignments": [
                    {
                        "paper_id": "p_fin1",
                        "target_folder_id": "f_flat",
                        "tags": ["投资者关注", "行为金融"],
                        "reason": "行为金融子方向研究",
                    }
                ],
            },
            ensure_ascii=False,
        )
        with (
            patch(
                "backend.routers.library.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "mock", "model": "deepseek-flash", "base_url": "http://127.0.0.1:1/v1", "api_key": "k"}),
            ),
            patch(
                "backend.routers.library.chat_completion",
                new=AsyncMock(return_value={"content": fake_plan}),
            ),
        ):
            r_dry = self.client.post("/api/library/auto-organize", json={"dry_run": True, "include_existing": True})
            self.assertEqual(r_dry.status_code, 200)
            dry_data = r_dry.json()
            self.assertEqual(dry_data["reparent_folders"][0]["parent_folder_name"], "金融与经济学")
            self.assertEqual(dry_data["assignments"][0]["target_folder_path"], "金融与经济学 / 行为金融")
            self.assertEqual(dry_data["assignments"][0]["tags"], ["投资者关注"])

            r_apply = self.client.post(
                "/api/library/auto-organize",
                json={"dry_run": False, "include_existing": True, "plan": dry_data},
            )
            self.assertEqual(r_apply.status_code, 200)
            self.assertEqual(r_apply.json()["reparented_folders"], 1)

        folders = self.client.get("/api/folders").json()["folders"]
        macro = next(f for f in folders if f["name"] == "金融与经济学")
        sub = next(f for f in folders if f["id"] == "f_flat")
        self.assertIsNone(macro["parent_id"])
        self.assertEqual(sub["parent_id"], macro["id"])
        lib = self.client.get("/api/library").json()
        p_fin = next(p for p in lib["papers"] if p["id"] == "p_fin1")
        self.assertIn("投资者关注", p_fin["tags"])

    def test_canonical_tag_consolidation_and_floescholar_branding(self) -> None:
        from unittest.mock import AsyncMock, patch
        from backend.db import db_session, utc_now_iso
        from backend.routers.library import _upsert_paper_tags
        from backend.services.metadata_enricher import normalize_canonical_tag

        # 验证 /api/health 返回 FloeScholar
        h = self.client.get("/api/health")
        self.assertEqual(h.status_code, 200)
        self.assertEqual(h.json()["app"], "FloeScholar")

        # 同义词与跨语种归一化
        self.assertEqual(normalize_canonical_tag("Attention"), "投资者关注")
        self.assertEqual(normalize_canonical_tag("有限注意力"), "投资者关注")
        self.assertEqual(normalize_canonical_tag("《新证券法》"), "交易制度与监管")
        self.assertEqual(normalize_canonical_tag("Transformers"), "Transformer")

        with db_session() as conn:
            now = utc_now_iso()
            conn.execute("INSERT INTO folders (id, name, created_at) VALUES ('fld_bf', '行为金融', ?)", (now,))
            conn.execute("INSERT INTO papers (id, title, pdf_path, created_at) VALUES ('p_tag1', 'Attention Study', '/tmp/t1.pdf', ?)", (now,))
            conn.execute("INSERT INTO papers (id, title, pdf_path, created_at) VALUES ('p_tag2', 'Limited Attention in China', '/tmp/t2.pdf', ?)", (now,))
            conn.execute("INSERT INTO paper_folders (paper_id, folder_id) VALUES ('p_tag1', 'fld_bf')")
            conn.execute("INSERT INTO paper_folders (paper_id, folder_id) VALUES ('p_tag2', 'fld_bf')")
            _upsert_paper_tags(conn, "p_tag1", ["Attention", "有限注意力", "行为金融", "统计套利"])
            _upsert_paper_tags(conn, "p_tag2", ["注意力", "散户投资者", "中国市场"])

        fake_cons = json.dumps(
            {
                "papers": [
                    {"id": "p_tag1", "tags": ["投资者关注", "资产定价与异象", "行为金融"]},
                    {"id": "p_tag2", "tags": ["投资者关注", "投资者行为", "中国A股"]},
                ]
            },
            ensure_ascii=False,
        )
        with (
            patch(
                "backend.routers.library.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "mock", "model": "deepseek-flash", "base_url": "http://127.0.0.1:1/v1", "api_key": "k"}),
            ),
            patch(
                "backend.routers.library.chat_completion",
                new=AsyncMock(return_value={"content": fake_cons}),
            ),
        ):
            r = self.client.post("/api/library/consolidate-tags")
            self.assertEqual(r.status_code, 200)
            data = r.json()
            self.assertTrue(data["ok"])
            tag_names = {t["name"]: t["count"] for t in data["tags"]}
            self.assertEqual(tag_names.get("投资者关注"), 2)
            # 属于“行为金融”文件夹的论文不再重复挂同名标签“行为金融”
            self.assertNotIn("行为金融", tag_names)
            # 旧零散/孤立标签已被自动清理
            self.assertNotIn("Attention", tag_names)

    def test_legacy_paperlist_migration_path_rewrite(self) -> None:
        from pathlib import Path
        from backend.db import db_session, init_db, utc_now_iso

        md_file = Path(self._tmp.name) / "legacy_note.md"
        md_file.write_text("# Old Paper\n\n> 本地文献笔记 · PaperList\n\n正文笔记。\n", encoding="utf-8")
        with db_session() as conn:
            conn.execute(
                """
                INSERT INTO papers (id, title, pdf_path, cover_path, note_md_path, created_at)
                VALUES (
                    'p_mig',
                    'Old Paper',
                    '/Users/u/Library/Application Support/PaperList/papers/p_mig/source.pdf',
                    '/Users/u/Library/Application Support/PaperList/papers/p_mig/cover.png',
                    ?,
                    ?
                )
                """,
                (str(md_file), utc_now_iso()),
            )
            conn.execute(
                """
                INSERT INTO blocks (id, paper_id, page_num, order_index, column_index, block_type, bbox_json, image_path)
                VALUES ('p_mig_b0', 'p_mig', 1, 0, 0, 'figure', '[0,0,1,1]',
                        '/Users/u/Library/Application Support/PaperList/papers/p_mig/figures/f1.png')
                """
            )

        init_db()
        with db_session() as conn:
            row = conn.execute("SELECT pdf_path, cover_path FROM papers WHERE id = 'p_mig'").fetchone()
            blk = conn.execute("SELECT image_path FROM blocks WHERE id = 'p_mig_b0'").fetchone()
            self.assertIn("/Application Support/FloeScholar/", row["pdf_path"])
            self.assertIn("/Application Support/FloeScholar/", row["cover_path"])
            self.assertIn("/Application Support/FloeScholar/", blk["image_path"])

        # 旧版笔记头 `> 本地文献笔记 · PaperList` 同样正常剥离
        notes_res = self.client.get("/api/papers/p_mig/notes").json()
        self.assertEqual(notes_res["free_notes"], "正文笔记。")

    def test_high_water_mark_reading_progress_and_empty_glyph_repair(self) -> None:
        from pathlib import Path
        from backend.db import db_session, utc_now_iso
        from backend.services.pdf_layout_engine import repair_missing_glyph_pdf_if_needed

        # 1. 阅读进度高水位线：到 100% / 已读 后前翻回第 1 页不得降级，显式 allow_progress_decrease=True 才可重置
        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, pdf_path, page_count, read_status, read_progress, last_page, created_at) VALUES (?, ?, ?, ?, 'unread', 0, 1, ?)",
                ("p_hwm", "High Water Test", "/tmp/hwm.pdf", 10, utc_now_iso()),
            )

        r1 = self.client.patch("/api/papers/p_hwm", json={"last_page": 6, "read_progress": 60, "read_status": "reading"})
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["paper"]["read_progress"], 60.0)

        # 滑回第 2 页时进度不能掉到 20%
        r2 = self.client.patch("/api/papers/p_hwm", json={"last_page": 2, "read_progress": 20, "read_status": "reading"})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["paper"]["last_page"], 2)
        self.assertEqual(r2.json()["paper"]["read_progress"], 60.0)

        # 读到底触发已读
        r3 = self.client.patch("/api/papers/p_hwm", json={"last_page": 10, "read_progress": 100, "read_status": "read"})
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3.json()["paper"]["read_status"], "read")
        self.assertEqual(r3.json()["paper"]["read_progress"], 100.0)

        # 读完后翻回第 1 页复盘：last_page 更新为 1，但依然保持已读和 100%
        r4 = self.client.patch("/api/papers/p_hwm", json={"last_page": 1, "read_progress": 1, "read_status": "reading"})
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(r4.json()["paper"]["last_page"], 1)
        self.assertEqual(r4.json()["paper"]["read_status"], "read")
        self.assertEqual(r4.json()["paper"]["read_progress"], 100.0)

        # 用户手动点击顶部「✓ 已读」切回在读（allow_progress_decrease=True）时允许重设
        r5 = self.client.patch(
            "/api/papers/p_hwm",
            json={"read_status": "reading", "read_progress": 15, "allow_progress_decrease": True},
        )
        self.assertEqual(r5.status_code, 200)
        self.assertEqual(r5.json()["paper"]["read_status"], "reading")
        self.assertEqual(r5.json()["paper"]["read_progress"], 15.0)

        # 2. 对真实缺字形 PDF（若存在）及常规 PDF 检测：常规 PDF 不触发误修
        normal_pdf = Path(self._tmp.name) / "normal.pdf"
        import fitz

        d = fitz.open()
        pg = d.new_page()
        pg.insert_text((60, 80), "Normal ASCII Test", fontsize=12)
        d.save(str(normal_pdf))
        d.close()
        self.assertFalse(repair_missing_glyph_pdf_if_needed(normal_pdf))

    def test_context_usage_zero_before_chat_and_tracks_after_messages(self) -> None:
        from backend.db import db_session, utc_now_iso

        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, abstract, pdf_path, created_at) VALUES ('p_ctx', 'Ctx Paper', 'Some abstract', '/tmp/ctx.pdf', ?)",
                (utc_now_iso(),),
            )
            conn.execute(
                "INSERT INTO chat_sessions (id, paper_id, title, created_at, updated_at) VALUES ('s_empty', 'p_ctx', '新对话', ?, ?)",
                (utc_now_iso(), utc_now_iso()),
            )
            conn.execute(
                "INSERT INTO chat_sessions (id, paper_id, title, created_at, updated_at) VALUES ('s_used', 'p_ctx', '已对话', ?, ?)",
                (utc_now_iso(), utc_now_iso()),
            )
            conn.execute(
                "INSERT INTO chat_messages (id, session_id, paper_id, role, content, prompt_tokens, completion_tokens, created_at) "
                "VALUES ('m_u1', 's_used', 'p_ctx', 'user', '核心创新点是什么？', 0, 0, ?)",
                (utc_now_iso(),),
            )
            conn.execute(
                "INSERT INTO chat_messages (id, session_id, paper_id, role, content, prompt_tokens, completion_tokens, created_at) "
                "VALUES ('m_a1', 's_used', 'p_ctx', 'assistant', '本文提出了一种新方法。', 4200, 180, ?)",
                (utc_now_iso(),),
            )

        with patch(
            "backend.routers.chat.resolve_endpoint_with_auto_local",
            new=AsyncMock(return_value={"id": "deepseek", "model": "deepseek-flash", "base_url": "https://api.deepseek.com/v1", "api_key": "k"}),
        ):
            r_none = self.client.get("/api/papers/p_ctx/chat/context-usage")
            self.assertEqual(r_none.status_code, 200)
            d_none = r_none.json()
            self.assertEqual(d_none["used_tokens"], 0)
            self.assertEqual(d_none["used_pct"], 0.0)
            self.assertEqual(d_none["remaining_pct"], 100.0)

            r_empty = self.client.get("/api/papers/p_ctx/chat/context-usage?session_id=s_empty")
            self.assertEqual(r_empty.status_code, 200)
            d_empty = r_empty.json()
            self.assertEqual(d_empty["used_tokens"], 0)
            self.assertEqual(d_empty["used_pct"], 0.0)
            self.assertEqual(d_empty["remaining_pct"], 100.0)

            r_used = self.client.get("/api/papers/p_ctx/chat/context-usage?session_id=s_used")
            self.assertEqual(r_used.status_code, 200)
            d_used = r_used.json()
            self.assertEqual(d_used["used_tokens"], 4380)
            self.assertGreater(d_used["used_pct"], 0.0)
            self.assertLess(d_used["remaining_pct"], 100.0)

    def test_auto_organize_retry_on_reasoning_exhaustion_and_import_rollback(self) -> None:
        from pathlib import Path
        from backend.db import db_session, utc_now_iso

        # 1. 导入过程中若解析异常，必须原子回滚，不得残留 parse_status='parsing' 记录
        bad_pdf = Path(self._tmp.name) / "broken_import.pdf"
        bad_pdf.write_bytes(b"%PDF-1.4\nbroken")
        with (
            patch("backend.routers.library.parse_pdf_document", side_effect=RuntimeError("mock boom")),
            self.assertRaises(RuntimeError),
        ):
            self.client.post("/api/library/import-local-path", json={"path": str(bad_pdf)})
        with db_session() as conn:
            leftover = conn.execute("SELECT id FROM papers WHERE title LIKE '%broken_import%' OR parse_status = 'parsing'").fetchall()
            self.assertEqual(len(leftover), 0)

        # 2. 模拟首次 AI 自动归类因思维链耗尽预算返回空 content，自动用精简载荷重试一次并成功
        with db_session() as conn:
            conn.execute(
                "INSERT INTO papers (id, title, pdf_path, parse_status, created_at) VALUES ('p_org_retry', 'PatchTST Paper', '/tmp/p.pdf', 'done', ?)",
                (utc_now_iso(),),
            )
        valid_plan = json.dumps(
            {
                "new_folders": [
                    {"temp_id": "m1", "name": "深度学习", "parent_folder_id": None, "color": "#3b82f6"},
                    {"temp_id": "s1", "name": "时间序列预测", "parent_folder_id": "m1", "color": "#2dd4bf"},
                ],
                "reparent_folders": [],
                "assignments": [
                    {"paper_id": "p_org_retry", "target_folder_id": "s1", "tags": ["时间序列", "Transformer"], "reason": "时序建模"}
                ],
            },
            ensure_ascii=False,
        )
        calls = [
            {"content": "", "reasoning": "thinking consumed 6000 tokens...", "prompt_tokens": 500, "completion_tokens": 6000},
            {"content": valid_plan, "reasoning": "", "prompt_tokens": 300, "completion_tokens": 180},
        ]
        with (
            patch(
                "backend.routers.library.resolve_endpoint_with_auto_local",
                new=AsyncMock(return_value={"id": "deepseek", "model": "deepseek-flash", "base_url": "https://api.deepseek.com/v1", "api_key": "k"}),
            ),
            patch("backend.routers.library.chat_completion", new=AsyncMock(side_effect=calls)),
        ):
            r_org = self.client.post("/api/library/auto-organize", json={"dry_run": True})
        self.assertEqual(r_org.status_code, 200)
        data = r_org.json()
        self.assertEqual(len(data["assignments"]), 1)
        self.assertEqual(data["assignments"][0]["target_folder_name"], "时间序列预测")

    def test_fast_init_db_and_ondemand_paper_calibration(self) -> None:
        import time
        from backend.db import db_session, init_db, utc_now_iso

        # 构造批量论文块与句子，验证 init_db() 不再启动期全库扫描、打开单篇详情时才按需校准
        with db_session() as conn:
            for pi in range(15):
                pid = f"p_fast_{pi}"
                conn.execute(
                    "INSERT INTO papers (id, title, pdf_path, translation_status, translated_blocks, total_translatable_blocks, created_at) "
                    "VALUES (?, ?, '/tmp/f.pdf', 'done', 0, 2, ?)",
                    (pid, f"Fast Paper {pi}", utc_now_iso()),
                )
                for bi in range(40):
                    bid = f"{pid}_b{bi}"
                    zh = "已译标题" if (pi == 0 and bi == 0) else ""
                    conn.execute(
                        "INSERT INTO blocks (id, paper_id, page_num, order_index, column_index, block_type, bbox_json, text_en, text_zh) "
                        "VALUES (?, ?, 1, ?, 0, 'paragraph', '[0,0,1,0.1]', 'English sentence.', ?)",
                        (bid, pid, bi, zh),
                    )
                    conn.execute(
                        "INSERT INTO sentences (id, paper_id, block_id, sent_index, text_en, text_zh, rects_json) "
                        "VALUES (?, ?, ?, 0, 'English sentence.', '', '[]')",
                        (f"{bid}_s0", pid, bid),
                    )

        t0 = time.perf_counter()
        init_db()
        elapsed_ms = (time.perf_counter() - t0) * 1000
        self.assertLess(elapsed_ms, 250.0)

        # 未点击打开前，p_fast_0 保持原值不被启动脚本扫描改写；点击 GET /api/papers/p_fast_0 后按需同步句译与进度
        res = self.client.get("/api/papers/p_fast_0")
        self.assertEqual(res.status_code, 200)
        d = res.json()
        self.assertEqual(d["paper"]["translated_blocks"], 1)
        self.assertEqual(d["paper"]["translation_status"], "partial")
        self.assertEqual(d["sentences"][0]["text_zh"], "已译标题")


if __name__ == "__main__":
    unittest.main()
