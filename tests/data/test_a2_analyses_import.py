"""A2-06 解析、套路与变式的批次导入兼容验证。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.catalog import ROOT
from scripts.import_batch import FORMAT, prepare
from scripts.migrate_v1_to_v2 import apply
from scripts.validation import ValidationService
from xc.learning.browse import slot_markdown
from xc.learning.method_practice import MethodPracticeService
from xc.repository import Repository
from xc.training import TrainingService

from tests.data.test_d1_import_batch import occurrence, paper, source

BATCH = "K6-TEST-006"
QUESTION = "Q-ORIGINAL-NA-000011"
STRATEGY = "STR-BATCH-ENG"
VARIATION = "VAR-BATCH-001"
SOURCE = "SRC-BATCH-006"


def analysis(identifier, solution_key, role, **overrides):
    item = {
        "schema_version": 1, "id": identifier, "question_id": QUESTION, "question_revision": 1,
        "solution_key": solution_key, "role": role, "origin": "own_analysis",
        "layers": {"l3_standard": {"content": "常规解法：先求工作总量最小公倍数。"}}, "references": [],
        "evidence": {"kind": "manual_review"}, "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def strategy(**overrides):
    item = {
        "schema_version": 1, "id": STRATEGY, "module": "quantitative",
        "title": "总量取最小公倍数", "method_ids": ["M-001"], "node_ids": ["QR-ENG-01-001"],
        "reference_ids": [], "conditions": ["多人合作同一工作量", "各自效率恒定"],
        "exclusions": ["效率随时间变化时不适用"], "steps": ["取最小公倍数作总量"],
        "counterexamples": [], "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


def strategy_link(**overrides):
    item = {
        "schema_version": 1, "id": "QSL-BATCH-001", "question_id": QUESTION, "question_revision": 1,
        "strategy_id": STRATEGY, "solution_key": "SOL-BATCH-STD", "role": "preferred",
        "applicability": "applicable", "matched_conditions": ["同一工作量"],
        "evidence": {"kind": "verified_calc"}, "verification": "verified",
        "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def variation(**overrides):
    item = {
        "schema_version": 1, "id": VARIATION, "module": "quantitative",
        "title": "工程问题变式", "origin": "original",
        "members": [
            {"kind": "question", "id": QUESTION, "relation": "original", "note": None},
            {"kind": "node", "id": "QR-ENG-01-001", "relation": "variant", "note": None},
        ],
        "changed_conditions": ["合作人数或效率发生变化"], "source_refs": [],
        "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


class AnalysisBatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "repo"
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.batch = self.base / "batch"
        self.batch.mkdir()

    def write_manifest(self, files):
        (self.batch / "manifest.json").write_text(json.dumps(
            {"format": FORMAT, "batch_id": BATCH, "files": files, "distribution": "private"},
            ensure_ascii=False), encoding="utf-8")

    def write_jsonl(self, name, items):
        (self.batch / name).write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    def write_yaml(self, name, item):
        (self.batch / name).write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False),
                                       encoding="utf-8")

    def seed(self, *, analyses=None, link=None, variation_record=None):
        self.write_manifest({
            "analysis": "analyses.jsonl", "strategy_link": "links.jsonl",
            "strategy": f"{STRATEGY}.yaml", "variation": f"{VARIATION}.yaml",
            "source": "sources.jsonl",
        })
        self.write_jsonl("analyses.jsonl", analyses if analyses is not None else [
            analysis("ANA-BATCH-001", "SOL-BATCH-STD", "standard",
                     layers={"l1_focus": {"content": "抓住效率恒定这一条件。"},
                             "l3_standard": {"content": "常规解法：先求工作总量最小公倍数。"}}),
            analysis("ANA-BATCH-002", "SOL-BATCH-FAST", "shortcut",
                     origin="source_analysis", source_ref=SOURCE,
                     layers={"l4_shortcut": {"content": "速解：套用比例分配。"}},
                     evidence={"kind": "source_analysis"}),
        ])
        self.write_jsonl("links.jsonl", [link if link is not None else strategy_link()])
        self.write_jsonl("sources.jsonl", [source(id=SOURCE, title="第三方整理版本")])
        self.write_yaml(f"{STRATEGY}.yaml", strategy())
        self.write_yaml(f"{VARIATION}.yaml", variation_record if variation_record is not None else variation())

    def apply_batch(self):
        changes, originals, report = prepare(self.root, self.batch)
        self.assertEqual(report["counts"].get("analysis"), 2)
        apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(ValidationService(self.root).validate().errors, [])
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(repo.refresh().errors, ())
        return repo

    def test_imported_analyses_keep_origin_layers_and_legacy_solutions(self):
        self.seed()
        repo = self.apply_batch()
        outlines = repo.analyses(QUESTION, drafts=True)
        self.assertEqual({item["id"] for item in outlines}, {"ANA-BATCH-001", "ANA-BATCH-002"})
        self.assertEqual({item["origin"] for item in outlines},
                         {"own_analysis", "source_analysis"})
        for outline in outlines:
            self.assertIsInstance(outline["layers"], list)
            self.assertNotIn("content", json.dumps(outline, ensure_ascii=False))
            self.assertNotIn("layers", outline.keys() - {"layers"})

        revealed = repo.analyses(QUESTION, drafts=True, revealed=True)
        by_id = {item["id"]: item for item in revealed}
        self.assertEqual(by_id["ANA-BATCH-002"]["source_ref"], SOURCE)
        self.assertIn("l4_shortcut", by_id["ANA-BATCH-002"]["layers"])
        self.assertNotIn("l2_pattern", by_id["ANA-BATCH-002"]["layers"])

        slot = occurrence(question_id=QUESTION, option_key_map=None, answer_in_paper=None)
        folded = slot_markdown(slot, paper(), {"stem": "题干", "options": []},
                               analyses=outlines, revealed=False)
        self.assertIn("默认折叠", folded)
        self.assertNotIn("常规解法", folded)
        full = slot_markdown(slot, paper(), {"stem": "题干", "options": []},
                             analyses=revealed, revealed=True)
        self.assertIn("自研解析", full)
        self.assertIn("参考解析", full)
        self.assertIn(SOURCE, full)
        self.assertIn("常规解法：先求工作总量最小公倍数。", full)
        selected = slot_markdown(slot, paper(), {"stem": "题干", "options": []},
                                 analyses=revealed, revealed=True, layers={"l4_shortcut"})
        self.assertIn("速解：套用比例分配。", selected)
        self.assertNotIn("常规解法", selected)
        self.assertNotIn("L2", selected)

        # 未 Reveal 的解析正文不能被搜索索引泄漏。
        self.assertEqual(repo.search("analysis", "常规解法", drafts=True), [])

        # 没有独立解析记录的旧题仍保留内嵌 solutions，并明确显示暂无解析。
        legacy = next(item for item in repo.search("question", drafts=True, limit=-1)
                      if item.get("solutions"))
        legacy_id = legacy["id"]
        self.assertEqual(repo.analyses(legacy_id, drafts=True), [])
        raw = repo.get("question", legacy_id, drafts=True)
        self.assertTrue(raw["solutions"])
        legacy_text = slot_markdown(occurrence(question_id=legacy_id), paper(),
                                    raw, analyses=repo.analyses(legacy_id, drafts=True))
        self.assertIn("暂无解析", legacy_text)
        self.assertIn(raw["stem"], legacy_text)

    def test_imported_strategy_link_and_variation_are_queryable_and_usable(self):
        self.seed()
        repo = self.apply_batch()
        links = repo.question_strategies(QUESTION, drafts=True)
        self.assertEqual([item["link"]["id"] for item in links], ["QSL-BATCH-001"])
        self.assertEqual(links[0]["strategy"]["id"], STRATEGY)
        rows = repo.strategy_questions(STRATEGY, drafts=True)
        self.assertEqual([row["question"]["id"] for row in rows], [QUESTION])
        self.assertNotIn("correct_answer", rows[0]["question"])
        groups = repo.variations(member_kind="question", member_id=QUESTION, drafts=True)
        self.assertEqual([item["id"] for item in groups], [VARIATION])
        self.assertEqual({member["relation"] for member in groups[0]["members"]},
                         {"original", "variant"})
        self.assertEqual(repo.variations(module="quantitative", drafts=True)[0]["id"], VARIATION)

        service = MethodPracticeService(repo, TrainingService(self.root / "data/user.sqlite3"),
                                        lambda _: True)
        solutions = service.solutions(QUESTION, drafts=True)
        self.assertEqual([item["strategy_id"] for item in solutions], [STRATEGY])
        self.assertTrue(service.next_question(STRATEGY, drafts=True) is not None)

    def test_batch_rejects_unattributed_source_analysis(self):
        bad = analysis("ANA-BATCH-003", "SOL-BATCH-BAD", "shortcut",
                       origin="source_analysis", source_ref=None,
                       layers={"l4_shortcut": {"content": "无来源速解"}})
        self.seed(analyses=[bad])
        with self.assertRaisesRegex(ValueError, "source_ref|来源"):
            prepare(self.root, self.batch)
        self.assertFalse((self.root / "questions/analyses").exists())

    def test_batch_rejects_applicable_link_without_verification_or_original_variation(self):
        self.seed(link=strategy_link(verification="unverified"))
        with self.assertRaisesRegex(ValueError, "可用关联必须经过验证"):
            prepare(self.root, self.batch)
        self.seed()
        bad_variation = variation()
        bad_variation["members"] = [
            {"kind": "question", "id": QUESTION, "relation": "variant", "note": None},
            {"kind": "node", "id": "QR-ENG-01-001", "relation": "variant", "note": None},
        ]
        self.seed(variation_record=bad_variation)
        with self.assertRaisesRegex(ValueError, "变式组必须包含原始成员"):
            prepare(self.root, self.batch)


if __name__ == "__main__":
    unittest.main()
