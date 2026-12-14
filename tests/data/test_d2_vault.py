"""D2-05 在临时 Obsidian Vault 中验收四轴投影、反链、修订一致性与长卷阅读。

Vault 里同时存在 `.obsidian/`、手写笔记和同名人工笔记；投影只能写自己的
生成目录，不能覆盖手写内容，链接必须在离线状态下指向真实文件。
"""
import hashlib
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.catalog import ROOT
from scripts.export_obsidian_views import (build, desktop_status, front_matter, is_generated,
                                           outdated, plan, apply, revision_of)
from xc.repository import Repository

PAPER = "PAPER-D1-VAULT-001"
MODULE_QUESTIONS = {
    "political_theory": "Q-ORIGINAL-NA-000006",
    "general_knowledge": "Q-ORIGINAL-NA-000007",
    "verbal_reasoning": "Q-ORIGINAL-NA-000008",
    "logical_reasoning": "Q-ORIGINAL-NA-000009",
    "data_analysis": "Q-ORIGINAL-NA-000010",
    "quantitative": "Q-ORIGINAL-NA-000011",
}
ROUNDS = 6                                   # 36 个题位 + 1 个缺题位，构成"长卷"
SLOTS = ROUNDS * len(MODULE_QUESTIONS) + 1
ASSET = "ASSET-D1-VAULT-001"
LINK = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")


def occurrence(ordinal, module, question_id, **overrides):
    item = {
        "schema_version": 1, "id": f"OCC-D1-VAULT-{ordinal:03d}", "paper_id": PAPER,
        "slot_key": f"S{ordinal:03d}", "ordinal": ordinal, "source_number": str(ordinal),
        "number_basis": "source_order", "module": module, "module_basis": "overview_table",
        "question_id": question_id, "question_revision": 1,
        "completeness": "present", "reason": None, "option_key_map": None,
        "answer_in_paper": None, "material_ids": [], "group_id": None,
        "source_locator": None, "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


class VaultProjectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private", "generated"))
        self.output = self.root / "knowledge/private/generated"
        self.seed()
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        self.paper_ids = [question_id for question_id in MODULE_QUESTIONS.values()]

    # ---------- fixture ----------

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def edit_question(self, qid, **changes):
        for path in sorted((self.root / "questions").rglob("*.jsonl")):
            lines = path.read_text(encoding="utf-8").splitlines()
            changed = False
            for index, line in enumerate(lines):
                item = json.loads(line)
                if item.get("id") == qid:
                    item.update(changes)
                    lines[index] = json.dumps(item, ensure_ascii=False)
                    changed = True
            if changed:
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def seed(self):
        slots = []
        ordinal = 0
        for _ in range(ROUNDS):
            for module, qid in MODULE_QUESTIONS.items():
                ordinal += 1
                slots.append(occurrence(ordinal, module, qid))
        ordinal += 1
        slots.append(occurrence(ordinal, "quantitative", None, completeness="missing",
                                question_revision=None, reason="来源未收录本题"))
        self.write_jsonl("questions/paper/d1-vault.jsonl", [{
            "id": PAPER, "profile_id": "PROFILE-ORIGINAL-000001", "revision": 1,
            "group_ids": [], "question_ids": list(MODULE_QUESTIONS.values()),
            "sequence": list(MODULE_QUESTIONS.values()), "source_refs": [], "status": "draft",
            "exam_series": "provincial", "region_code": "CN-SC", "exam_year": 2024,
            "exam_date": None, "session_label": None, "variant_raw": "统考",
            "variant_normalized": "tongkao", "source_nature": "合成 fixture，用于投影验收",
            "question_number_basis": "source_order",
            "expected_slots": SLOTS, "observed_slots": SLOTS, "completeness": "partial",
        }])
        self.write_jsonl("questions/occurrence/d1-vault.jsonl", slots)

        # 一个真实存在的素材，稍后在索引不动的前提下删掉文件，验证缺图提示。
        data = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        (self.root / "questions/assets").mkdir(parents=True, exist_ok=True)
        (self.root / "questions/assets/vault.png").write_bytes(data)
        self.write_jsonl("questions/asset/d1-vault.jsonl", [{
            "id": ASSET, "path": "vault.png", "media_type": "image/png",
            "sha256": hashlib.sha256(data).hexdigest(), "alt": "投影验收图",
        }])
        self.edit_question("Q-ORIGINAL-NA-000011", assets=[ASSET])

        # Vault：真实配置目录 + 手写笔记。
        (self.root / ".obsidian").mkdir()
        (self.root / ".obsidian/app.json").write_text('{"legacyEditor": false}', encoding="utf-8")
        (self.root / "我的读书笔记.md").write_text("# 手写笔记\n\n不属于生成内容。\n", encoding="utf-8")

    # ---------- helpers ----------

    def generate(self, *, per_question=True):
        files, warnings = build(self.repo, drafts=True, output=self.output, per_question=per_question)
        changes = plan(self.output, files)
        apply(self.output, files, changes)
        return files, warnings, changes

    def notes(self):
        return [path for path in sorted(self.output.rglob("*.md"))]

    def unresolved_links(self, text):
        missing = set()
        for target in LINK.findall(text):
            name = target.strip()
            if (self.output / f"{name}.md").exists() or (self.output / name).exists():
                continue
            if any((self.root / "knowledge").rglob(f"{name}.md")):
                continue
            if (self.root / f"{name}.md").exists():
                continue
            missing.add(name)
        return missing

    # ---------- 用例 ----------

    def test_projection_carries_one_revision_and_leaves_manual_notes_alone(self):
        manual_config = (self.root / ".obsidian/app.json").read_bytes()
        manual_note = (self.root / "我的读书笔记.md").read_bytes()
        files, _, _ = self.generate()
        self.assertTrue(self.output.is_dir())
        self.assertEqual((self.root / ".obsidian/app.json").read_bytes(), manual_config)
        self.assertEqual((self.root / "我的读书笔记.md").read_bytes(), manual_note)
        self.assertFalse(list(self.output.rglob("*.xc-tmp")))
        revision = self.repo.revision()
        self.assertGreater(revision, 0)
        for path in self.notes():
            text = path.read_text(encoding="utf-8")
            self.assertTrue(is_generated(text), path)
            self.assertEqual(revision_of(text), revision, path)
        self.assertEqual(desktop_status(self.repo), "")

    def test_every_wikilink_resolves_offline(self):
        self.generate()
        unresolved = {}
        for path in self.notes():
            missing = self.unresolved_links(path.read_text(encoding="utf-8"))
            if missing:
                unresolved[path.relative_to(self.output).as_posix()] = sorted(missing)
        self.assertEqual(unresolved, {})

    def test_long_paper_lists_every_slot_including_the_missing_one(self):
        self.generate()
        text = (self.output / f"原卷/{PAPER}.md").read_text(encoding="utf-8")
        numbered = [int(match[1]) for line in text.splitlines()
                    if (match := re.match(r"^(\d+)\. 来源序号 ", line))]
        self.assertEqual(numbered, list(range(1, SLOTS + 1)))
        self.assertIn(f"{SLOTS}. 来源序号 {SLOTS}（原卷题号未知） · 缺题：来源未收录本题", text)
        self.assertIn("题位：37 个", text)

    def test_manual_note_with_a_generated_name_is_kept(self):
        conflict = self.output / "知识点/QR-CMB-02-001.md"
        conflict.parent.mkdir(parents=True, exist_ok=True)
        conflict.write_text("# 我自己写的节点笔记\n", encoding="utf-8")
        files, _, changes = self.generate()
        self.assertIn("知识点/QR-CMB-02-001.md", changes["conflicts"])
        self.assertEqual(conflict.read_text(encoding="utf-8"), "# 我自己写的节点笔记\n")
        self.assertTrue((self.output / "原卷索引.md").exists())
        # 同名人工笔记仍在，所以指向它的反链依然可读。
        self.assertEqual(self.unresolved_links((self.output / "原卷索引.md").read_text(encoding="utf-8")), set())

    def test_outdated_view_is_reported_after_the_content_moves(self):
        self.generate()
        before = self.repo.revision()
        self.assertEqual(outdated(self.output, before), [])
        node = self.root / "knowledge/quantitative/CMB/CMB-02/QR-CMB-02-001.md"
        text = node.read_text(encoding="utf-8")
        node.write_text(text + "\n补充一段说明。\n", encoding="utf-8")
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        after = self.repo.revision()
        self.assertGreater(after, before)
        stale = outdated(self.output, after)
        self.assertIn("原卷索引.md", stale)
        self.assertIn("过", desktop_status(self.repo))

    def test_missing_image_is_reported_and_not_linked(self):
        self.generate()
        (self.root / "questions/assets/vault.png").unlink()
        files, warnings = build(self.repo, drafts=True, output=self.output, per_question=True)
        self.assertTrue(any("缺图" in warning for warning in warnings), warnings)
        text = files["题目/Q-ORIGINAL-NA-000011.md"]
        self.assertNotIn("vault.png", text)
        self.assertIn("## 选项", text)


if __name__ == "__main__":
    unittest.main()
