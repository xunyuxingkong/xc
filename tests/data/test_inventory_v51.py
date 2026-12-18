"""A5-01 inventory regression fixture: fully original synthetic content."""
import json
import tempfile
import unittest
from pathlib import Path
from random import Random

import yaml

from scripts.inventory_v51 import inventory, render_markdown

SEED = 20261218


def question(qid, *, status="draft", source="original", node="QR-TST-01-001",
             answer_status="provided", revision=1, stem=None):
    return {
        "id": qid, "module": "quantitative", "status": status,
        "source": {"type": source}, "primary_node_id": node,
        "related_node_ids": [], "method_ids": [], "material_ids": [],
        "assets": [], "group_id": None, "answer_status": answer_status,
        "correct_answer": ["A"], "revision": revision,
        "stem": stem or f"原创夹具题面 {qid}",
        "classification_status": "classified" if node else "unclassified",
    }


class InventoryV51Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.root = root
        (root / "knowledge/quantitative/TST/TST-01").mkdir(parents=True)
        (root / "knowledge/learning/strategies").mkdir(parents=True)
        (root / "knowledge/learning/variations").mkdir(parents=True)
        for name in ("original", "occurrence", "paper", "strategy_links", "analyses"):
            (root / "questions" / name).mkdir(parents=True)
        taxonomy = {"version": 2, "modules": [{
            "id": "quantitative", "name": "数量关系", "categories": [{
                "id": "QR-TST", "name": "夹具", "models": [{
                    "id": "TST-01", "name": "夹具模型", "nodes": [
                        {"id": "QR-TST-01-001", "name": "夹具节点", "status": "draft"}]}]}]}]}
        (root / "knowledge/taxonomy.yaml").write_text(
            yaml.safe_dump(taxonomy, allow_unicode=True), encoding="utf-8")
        node = {"id": "QR-TST-01-001", "module": "quantitative", "title": "夹具节点",
                "status": "draft", "learning": {"signals": ["原创信号甲", "原创信号乙"]}}
        (root / "knowledge/quantitative/TST/TST-01/QR-TST-01-001.md").write_text(
            "---\n" + yaml.safe_dump(node, allow_unicode=True) + "---\n正文\n", encoding="utf-8")
        for sid in ("STR-TST-001", "STR-TST-002", "STR-TST-003"):
            (root / f"knowledge/learning/strategies/{sid}.yaml").write_text(
                yaml.safe_dump({"id": sid, "module": "quantitative", "status": "draft"}),
                encoding="utf-8")
        variation = {"id": "VAR-TST-001", "module": "quantitative", "status": "draft",
                     "members": [{"kind": "question", "id": "Q-TST-001", "relation": "original"},
                                 {"kind": "node", "id": "QR-TST-01-001", "relation": "variant"}]}
        (root / "knowledge/learning/variations/VAR-TST-001.yaml").write_text(
            yaml.safe_dump(variation, allow_unicode=True), encoding="utf-8")

        questions = [
            question("Q-TST-001"),                                            # 原创草稿
            question("Q-TST-002", source="exam"),                             # 真题草稿
            question("Q-TST-003", status="verified", source="exam"),          # 已核标签
            question("Q-TST-004", status="verified", source="exam",
                     answer_status="disputed"),                               # 争议答案
            question("Q-TST-005", status="verified", source="exam",
                     stem="原创夹具题面 Q-TST-003"),                           # 同题异卷/重复族
            question("Q-TST-006", source="exam", node=None),                  # 未分类
        ]
        Random(SEED).shuffle(questions)  # fixed seed: order must not matter
        self._jsonl("questions/original/questions.jsonl", questions)
        self._jsonl("questions/paper/papers.jsonl", [
            {"id": "PAPER-TST-A", "status": "draft"}, {"id": "PAPER-TST-B", "status": "draft"}])
        self._jsonl("questions/occurrence/occ.jsonl", [
            {"id": "OCC-1", "paper_id": "PAPER-TST-A", "question_id": "Q-TST-003"},
            {"id": "OCC-2", "paper_id": "PAPER-TST-B", "question_id": "Q-TST-003"}])
        links = [
            self._link("QSL-1", "Q-TST-003", "STR-TST-001", "applicable"),
            self._link("QSL-2", "Q-TST-003", "STR-TST-002", "applicable"),   # 两种可用策略
            self._link("QSL-3", "Q-TST-003", "STR-TST-003", "inapplicable"),  # 不适用
            self._link("QSL-4", "Q-TST-003", "STR-TST-001", "applicable", revision=99),  # 过期
        ]
        self._jsonl("questions/strategy_links/links.jsonl", links)
        self._jsonl("questions/analyses/a.jsonl", [
            {"id": "ANA-TST-1", "question_id": "Q-TST-003", "question_revision": 1}])

    def _jsonl(self, relative, rows):
        (self.root / relative).write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")

    @staticmethod
    def _link(lid, qid, sid, applicability, revision=1):
        return {"id": lid, "question_id": qid, "question_revision": revision,
                "strategy_id": sid, "applicability": applicability,
                "verification": "verified", "status": "draft"}

    def test_counts_and_reasons(self):
        report = inventory(self.root, seed=SEED)
        t = report["totals"]
        self.assertEqual((t["papers"], t["occurrences"], t["questions"]), (2, 2, 6))
        self.assertEqual(t["with_primary_node"], 5)
        self.assertEqual(t["nodes_with_signals"], 1)
        self.assertEqual(t["signals"], 2)
        # 原创草稿 + 已核可判分两题可辨型；真题草稿、未分类、争议题不可
        self.assertEqual(t["recognisable"], 3)
        self.assertEqual(t["gradable"], 5)
        self.assertEqual(t["visible"], 3)
        self.assertEqual(t["visible_with_drafts"], 6)
        self.assertEqual(t["verified_applicable_links"], 2)
        self.assertEqual(t["verified_inapplicable_links"], 1)
        self.assertEqual(t["stale_revision_links"], 1)
        self.assertEqual(t["with_two_applicable_strategies"], 1)
        self.assertEqual(t["variations"]["question_members"], 1)
        self.assertEqual(t["variations"]["node_members"], 1)
        self.assertEqual(t["variations"]["groups_with_two_questions"], 0)
        reasons = t["unavailable_reasons"]
        self.assertEqual(reasons["unclassified"], 1)
        self.assertEqual(reasons["label_unreviewed"], 2)   # 真题草稿 + 未分类真题草稿
        self.assertEqual(reasons["exam_lock"], 0)
        self.assertEqual(report["by_module"]["quantitative"]["recognisable"], 3)
        self.assertEqual(report["by_model"]["TST-01"]["questions"], 5)
        self.assertIn("可辨型（正式） 3", render_markdown(report))

    def test_read_only(self):
        before = {p.relative_to(self.root): p.read_bytes()
                  for p in self.root.rglob("*") if p.is_file()}
        inventory(self.root, seed=SEED)
        after = {p.relative_to(self.root): p.read_bytes()
                 for p in self.root.rglob("*") if p.is_file()}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
