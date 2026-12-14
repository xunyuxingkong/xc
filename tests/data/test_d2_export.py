"""D2 Obsidian 投影：dry-run、生成标识、只替换生成文件、缺题与缺图报告。"""
import base64
import hashlib
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts.catalog import ROOT
from scripts.export_obsidian_views import (
    apply, build, clear, is_generated, outdated, plan, safe_name,
)
from xc.repository import Repository

from tests.data.test_d1_contract import occurrence, paper


class ExportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.write_jsonl("questions/paper/d2-export.jsonl",
                         [paper(expected_slots=2, observed_slots=2,
                               question_ids=["Q-ORIGINAL-NA-000011"],
                               sequence=["Q-ORIGINAL-NA-000011"])])
        self.write_jsonl("questions/occurrence/d2-export.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源缺页", option_key_map=None, answer_in_paper=None),
        ])
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.output = self.root / "generated"

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def build(self, **kwargs):
        kwargs.setdefault("drafts", True)
        return build(self.repo, **kwargs)

    def test_dry_run_produces_a_plan_and_writes_nothing(self):
        files, warnings = self.build()
        changes = plan(self.output, files)
        self.assertFalse(self.output.exists())
        self.assertIn("原卷/PAPER-D1-DEMO-001.md", changes["added"])
        self.assertTrue(files["原卷/PAPER-D1-DEMO-001.md"].startswith("---\n"))
        self.assertEqual(warnings, [])

    def test_apply_writes_marked_notes(self):
        files, _ = self.build()
        changes = plan(self.output, files)
        written = apply(self.output, files, changes)
        self.assertIn("原卷/PAPER-D1-DEMO-001.md", written)
        text = (self.output / "原卷/PAPER-D1-DEMO-001.md").read_text(encoding="utf-8")
        self.assertTrue(is_generated(text))
        self.assertIn(f"xc_revision: {self.repo.revision()}", text)

    def test_second_apply_changes_nothing(self):
        files, _ = self.build()
        apply(self.output, files, plan(self.output, files))
        again = plan(self.output, files)
        self.assertEqual(again["added"], [])
        self.assertEqual(again["updated"], [])
        self.assertEqual(again["removed"], [])
        self.assertIn("原卷/PAPER-D1-DEMO-001.md", again["unchanged"])

    def test_manual_note_with_the_same_name_is_kept(self):
        target = self.output / "原卷/PAPER-D1-DEMO-001.md"
        target.parent.mkdir(parents=True)
        target.write_text("# 我的手写笔记\n", encoding="utf-8")
        files, _ = self.build()
        changes = plan(self.output, files)
        self.assertIn("原卷/PAPER-D1-DEMO-001.md", changes["conflicts"])
        apply(self.output, files, changes)
        self.assertEqual(target.read_text(encoding="utf-8"), "# 我的手写笔记\n")

    def test_stale_generated_note_is_removed(self):
        stale = self.output / "原卷/OLD.md"
        stale.parent.mkdir(parents=True)
        stale.write_text("---\nxc_generated: true\n---\n\n旧内容\n", encoding="utf-8")
        files, _ = self.build()
        changes = plan(self.output, files)
        self.assertIn("原卷/OLD.md", changes["removed"])
        apply(self.output, files, changes)
        self.assertFalse(stale.exists())

    def test_clear_removes_generated_notes_only(self):
        files, _ = self.build()
        apply(self.output, files, plan(self.output, files))
        manual = self.output / "原卷/手工.md"
        manual.write_text("# 手写\n", encoding="utf-8")
        removed = clear(self.output)
        self.assertIn("原卷/PAPER-D1-DEMO-001.md", removed)
        self.assertNotIn("原卷/手工.md", removed)
        self.assertTrue(manual.exists())

    def test_paper_note_keeps_the_missing_slot(self):
        files, _ = self.build(axes=("paper",))
        text = files["原卷/PAPER-D1-DEMO-001.md"]
        self.assertIn("缺题：来源缺页", text)
        self.assertIn("来源序号 2（原卷题号未知）", text)

    def test_marker_outside_front_matter_is_not_ours(self):
        self.assertFalse(is_generated("# 标题\n\nxc_generated: true\n"))
        self.assertTrue(is_generated("---\nxc_generated: true\n---\n\n正文\n"))
        self.assertTrue(is_generated("---\r\nxc_generated: true\r\n---\r\n"))

    def test_identifier_cannot_escape_the_output_directory(self):
        for value in ("../secret", "a/b", "", ".hidden"):
            with self.assertRaises(ValueError):
                safe_name(value)

    def test_unknown_axis_is_rejected(self):
        with self.assertRaises(ValueError):
            self.build(axes=("chapter",))

    def test_missing_image_is_reported(self):
        from scripts.export_obsidian_views import _missing_images

        class Fake:
            def __init__(self, path):
                self.path = path

            def asset_path(self, identifier):
                return self.path

        question = {"id": "Q-1", "assets": ["PIC"], "options": [{"asset_ids": ["PIC2", "PIC"]}]}
        self.assertEqual(_missing_images(Fake(None), question),
                         ["Q-1 缺图 PIC", "Q-1 缺图 PIC2"])
        self.assertEqual(_missing_images(Fake(self.root / "x.png"), question), [])


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


class ProjectionDetailTests(unittest.TestCase):
    """逐题投影、离线图片、生成失败保留上一版、过期报告。"""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.write_jsonl("questions/paper/d2-detail.jsonl",
                         [paper(expected_slots=1, observed_slots=1,
                               question_ids=["Q-ORIGINAL-NA-000011"],
                               sequence=["Q-ORIGINAL-NA-000011"])])
        self.write_jsonl("questions/occurrence/d2-detail.jsonl", [occurrence()])
        picture = self.root / "questions/assets/d2/dot.png"
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_bytes(PNG)
        self.write_jsonl("questions/asset/d2-detail.jsonl", [{
            "id": "ASSET-D2-PIC", "path": "d2/dot.png",
            "sha256": hashlib.sha256(PNG).hexdigest(),
            "media_type": "image/png", "alt": "图形选项"}])
        for path in (self.root / "questions/original").glob("*.jsonl"):
            lines = path.read_text(encoding="utf-8").splitlines()
            for index, line in enumerate(lines):
                item = json.loads(line)
                if item.get("id") == "Q-ORIGINAL-NA-000011":
                    item["assets"] = ["ASSET-D2-PIC"]
                    lines[index] = json.dumps(item, ensure_ascii=False)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        self.output = self.root / "knowledge/private/generated"

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def build(self, **kwargs):
        kwargs.setdefault("drafts", True)
        kwargs.setdefault("output", self.output)
        return build(self.repo, **kwargs)

    def touch_stem(self):
        """Change one question so the index revision has to move."""
        for path in (self.root / "questions/original").glob("*.jsonl"):
            lines = path.read_text(encoding="utf-8").splitlines()
            for index, line in enumerate(lines):
                item = json.loads(line)
                if item.get("id") == "Q-ORIGINAL-NA-000011":
                    item["stem"] = item["stem"] + "（修订）"
                    lines[index] = json.dumps(item, ensure_ascii=False)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def test_paper_note_links_the_picture_relatively(self):
        files, _ = self.build(axes=("paper",))
        text = files["原卷/PAPER-D1-DEMO-001.md"]
        match = re.search(r"!\[\]\((\.\./[^)]+)\)", text)
        self.assertIsNotNone(match)
        self.assertTrue((self.output / "原卷" / match.group(1)).resolve().is_file())

    def test_per_question_projection_is_opt_in(self):
        files, _ = self.build(axes=("paper",))
        self.assertFalse([name for name in files if name.startswith("题目/")])
        files, _ = self.build(axes=("paper",), per_question=True)
        self.assertIn("题目/Q-ORIGINAL-NA-000011.md", files)
        self.assertIn("题目索引.md", files)

    def test_question_note_keeps_the_source_and_drops_the_answer(self):
        files, _ = self.build(axes=("question",))
        text = files["题目/Q-ORIGINAL-NA-000011.md"]
        self.assertIn("## 题干", text)
        self.assertIn("## 出处", text)
        self.assertIn("PAPER-D1-DEMO-001", text)
        self.assertIn("## 知识位置", text)
        self.assertNotIn("correct_answer", text)
        self.assertNotIn("answer_in_paper", text)

    def test_question_without_a_slot_says_so(self):
        files, _ = self.build(axes=("question",))
        lonely = [name for name, body in files.items()
                  if name.startswith("题目/") and "尚未登记原卷题位" in body]
        self.assertTrue(lonely)

    def test_failed_write_keeps_the_previous_version(self):
        files, _ = self.build()
        apply(self.output, files, plan(self.output, files))
        before = {name: (self.output / name).read_bytes() for name in files}
        self.touch_stem()
        self.assertEqual(self.repo.refresh().errors, ())
        newer, _ = self.build()
        changes = plan(self.output, newer)
        self.assertTrue(changes["updated"] or changes["added"])
        with mock.patch("scripts.export_obsidian_views.os.replace", side_effect=OSError("磁盘已满")):
            with self.assertRaises(OSError):
                apply(self.output, newer, changes)
        for name, content in before.items():
            self.assertEqual((self.output / name).read_bytes(), content)
        self.assertEqual(list(self.output.rglob("*.xc-tmp")), [])

    def test_outdated_notes_are_reported_after_the_index_moves(self):
        files, _ = self.build()
        apply(self.output, files, plan(self.output, files))
        self.assertEqual(outdated(self.output, self.repo.revision()), [])
        self.touch_stem()
        status = self.repo.refresh()
        self.assertTrue(status.updated)
        self.assertIn("原卷/PAPER-D1-DEMO-001.md", outdated(self.output, status.revision))

    def test_second_replacement_failure_rolls_back_first_file(self):
        from os import replace

        files, _ = self.build()
        apply(self.output, files, plan(self.output, files))
        before = {name: (self.output / name).read_bytes() for name in files}
        newer = {name: body + "\n变更\n" for name, body in files.items()}
        changes = plan(self.output, newer)
        denied = self.output / changes["updated"][1]

        def fail_second(source, target):
            if target == denied:
                raise PermissionError("第二个文件被占用")
            replace(source, target)

        with mock.patch("scripts.export_obsidian_views.os.replace", side_effect=fail_second):
            with self.assertRaises(PermissionError):
                apply(self.output, newer, changes)
        self.assertEqual({name: (self.output / name).read_bytes() for name in files}, before)
        self.assertEqual(list(self.output.rglob("*.xc-tmp")), [])


if __name__ == "__main__":
    unittest.main()
