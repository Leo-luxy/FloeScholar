"""集成测试：论文导入、多级文件夹树 CRUD、拖拽归类、未分类筛选与 Markdown 笔记同步。"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

import fitz
from fastapi.testclient import TestClient


class TestLibraryAndFolders(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        os.environ["PAPERLIST_DATA_DIR"] = self._tmp.name
        from backend.db import init_db
        from backend.main import app

        init_db()
        self.client = TestClient(app)

        # 生成测试 PDF
        self.sample_pdf = Path(self._tmp.name) / "sample_paper.pdf"
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 80), "Test Paper for PaperList", fontsize=16)
        page.insert_text((72, 130), "1 Abstract", fontsize=12)
        page.insert_text((72, 155), "This paper studies synchronized bilingual reading. It supports folders.", fontsize=10.5)
        doc.save(str(self.sample_pdf))
        doc.close()

    def tearDown(self) -> None:
        os.environ.pop("PAPERLIST_DATA_DIR", None)
        self._tmp.cleanup()

    def test_folder_hierarchy_import_and_markdown_sync(self) -> None:
        # 1. 创建父文件夹与子文件夹
        r_parent = self.client.post("/api/folders", json={"name": "深度学习", "color": "#2dd4bf"})
        self.assertEqual(r_parent.status_code, 200)
        parent_id = r_parent.json()["id"]

        r_child = self.client.post("/api/folders", json={"name": "Transformer", "parent_id": parent_id, "color": "#3b82f6"})
        self.assertEqual(r_child.status_code, 200)
        child_id = r_child.json()["id"]

        # 2. 导入 PDF 到子文件夹
        with self.sample_pdf.open("rb") as fp:
            r_imp = self.client.post(
                "/api/library/import",
                files={"file": ("sample_paper.pdf", fp, "application/pdf")},
                data={"folder_id": child_id},
            )
        self.assertEqual(r_imp.status_code, 200)
        paper = r_imp.json()["paper"]
        pid = paper["id"]
        self.assertIn(child_id, paper["folder_ids"])

        # 3. 验证父文件夹递归计数自动汇总子文件夹文献数 (应为 1)
        r_folders = self.client.get("/api/folders")
        f_map = {f["id"]: f for f in r_folders.json()["folders"]}
        self.assertEqual(f_map[parent_id]["paper_count"], 1)
        self.assertEqual(f_map[child_id]["paper_count"], 1)

        # 筛选父文件夹应能自动包含子文件夹论文
        r_lib_parent = self.client.get(f"/api/library?folder_id={parent_id}")
        self.assertEqual(len(r_lib_parent.json()["papers"]), 1)

        # 验证标签筛选兼容大小写与前导 #
        self.client.patch(f"/api/papers/{pid}", json={"tags": ["Transformers"]})
        r_tag = self.client.get("/api/library?tag=%23transformers")
        self.assertEqual(len(r_tag.json()["papers"]), 1)

        # 4. 删除子文件夹时论文应保留并自动成为未分类
        r_del = self.client.delete(f"/api/folders/{child_id}")
        self.assertEqual(r_del.status_code, 200)

        r_unclassified = self.client.get("/api/library?folder_id=unclassified")
        self.assertEqual(len(r_unclassified.json()["papers"]), 1)
        self.assertEqual(r_unclassified.json()["papers"][0]["id"], pid)

        # 5. 阅读详情与轻编辑/恢复
        r_detail = self.client.get(f"/api/papers/{pid}")
        self.assertEqual(r_detail.status_code, 200)
        blocks = r_detail.json()["blocks"]
        para = next(b for b in blocks if b["block_type"] == "paragraph")

        self.client.patch(f"/api/papers/{pid}/blocks/{para['id']}", json={"is_hidden": True})
        hidden_detail = self.client.get(f"/api/papers/{pid}").json()
        self.assertTrue(any(b["id"] == para["id"] and b["is_hidden"] for b in hidden_detail["blocks"]))

        self.client.post(f"/api/papers/{pid}/blocks/restore-hidden")
        restored_detail = self.client.get(f"/api/papers/{pid}").json()
        self.assertTrue(any(b["id"] == para["id"] and not b["is_hidden"] for b in restored_detail["blocks"]))

        # 6. 高亮同步到本地 .md 笔记文件
        r_hl = self.client.post(
            f"/api/papers/{pid}/highlights",
            json={
                "block_id": para["id"],
                "page_num": 1,
                "rects": [{"page": 1, "x": 0.1, "y": 0.2, "w": 0.4, "h": 0.02}],
                "selected_text": "synchronized bilingual reading",
                "color": "amber",
                "note_text": "核心功能需求",
            },
        )
        self.assertEqual(r_hl.status_code, 200)
        md_content = r_hl.json()["markdown_content"]
        self.assertIn("synchronized bilingual reading", md_content)
        self.assertIn("核心功能需求", md_content)
        self.assertTrue(Path(paper["note_md_path"]).exists())


if __name__ == "__main__":
    unittest.main()
