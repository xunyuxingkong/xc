"""D1 查询投影：题位 LEFT JOIN、题次数与独立题数、答案安全与派生表。"""
import json
import shutil
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import yaml

from scripts.catalog import ROOT
from xc.repository import Repository

from tests.data.test_d1_contract import (analysis, occurrence, paper, strategy, strategy_link, variation)


class D1QueryTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.seed()
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        status = self.repo.refresh()
        self.assertEqual(status.errors, ())

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    def write_yaml(self, relative, item):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def seed(self):
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper()])
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
            occurrence(id="OCC-D1-DEMO-001-003", slot_key="S003", ordinal=3, source_number="3",
                       question_id="Q-ORIGINAL-NA-000001", completeness="incomplete",
                       reason="缺图", option_key_map=None, answer_in_paper=None),
        ])
        self.write_jsonl("questions/analyses/d1-demo.jsonl", [analysis()])
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [strategy_link()])
        self.write_yaml("knowledge/learning/strategies/STR-D1-ENG-LCM.yaml", strategy())
        self.write_yaml("knowledge/learning/variations/VAR-D1-DEMO-001.yaml", variation())

    # ---------- 题位 ----------

    def test_slots_keep_original_order_and_missing_slots(self):
        page = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(page["total"], 3)
        self.assertEqual([item["slot"]["ordinal"] for item in page["slots"]], [1, 2, 3])
        self.assertEqual([item["slot"]["id"] for item in page["slots"]],
                         ["OCC-D1-DEMO-001-001", "OCC-D1-DEMO-001-002", "OCC-D1-DEMO-001-003"])
        self.assertIsNone(page["slots"][1]["question"])
        self.assertEqual(page["slots"][1]["slot"]["completeness"], "missing")
        self.assertIsNotNone(page["slots"][0]["question"])

    def test_slots_are_paginated_with_stable_order(self):
        first = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True, offset=0, limit=2)
        second = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True, offset=2, limit=2)
        self.assertEqual(first["total"], 3)
        self.assertEqual(len(first["slots"]), 2)
        self.assertEqual(len(second["slots"]), 1)
        self.assertEqual(second["slots"][0]["slot"]["ordinal"], 3)
        tail = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True, offset=2, limit=None)
        self.assertEqual(tail, second)
        end = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True, offset=3, limit=None)
        self.assertEqual(end["slots"], [])
        self.assertEqual(end["total"], 3)

    def test_slots_reject_invalid_pagination(self):
        with self.assertRaises(ValueError):
            self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True, offset=-1)
        with self.assertRaises(ValueError):
            self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True, limit=0)

    def test_slot_count_and_question_count_are_separate(self):
        page = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(page["slot_count"], 3)
        self.assertEqual(page["question_count"], 2)
        counts = self.repo.occurrence_counts(drafts=True)
        self.assertEqual(counts, {"slots": 3, "questions": 2, "missing_slots": 1})

    def test_slot_questions_deduplicate_in_first_appearance_order(self):
        questions = self.repo.paper_slot_questions("PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual([item["id"] for item in questions],
                         ["Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000001"])

    def test_published_only_hides_draft_slots(self):
        self.assertEqual(self.repo.paper_slots("PAPER-D1-DEMO-001")["total"], 0)
        self.assertEqual(self.repo.occurrence_counts()["slots"], 0)

    # ---------- 答案安全 ----------

    def test_slot_projection_hides_paper_answer_and_mapping(self):
        slot = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)["slots"][0]["slot"]
        self.assertNotIn("answer_in_paper", slot)
        self.assertNotIn("option_key_map", slot)
        self.assertEqual(slot["slot_key"], "S001")

    def test_slot_question_hides_answer_and_explanation(self):
        question = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)["slots"][0]["question"]
        for field in ("correct_answer", "solutions", "grading", "pitfalls", "explanation_status"):
            self.assertNotIn(field, question)
        self.assertIn("stem", question)

    def test_generic_get_and_search_redact_new_kinds(self):
        slot = self.repo.get("occurrence", "OCC-D1-DEMO-001-001", drafts=True)
        self.assertNotIn("answer_in_paper", slot)
        found = self.repo.search("occurrence", drafts=True)
        self.assertTrue(found)
        self.assertTrue(all("answer_in_paper" not in item for item in found))

    def test_analysis_outline_hides_solution_text(self):
        outlines = self.repo.analyses("Q-ORIGINAL-NA-000011", drafts=True)
        self.assertEqual(len(outlines), 1)
        self.assertEqual(outlines[0]["layers"], ["l3_standard"])
        self.assertNotIn("content", json.dumps(outlines[0], ensure_ascii=False))

    def test_analysis_reveal_returns_full_layers(self):
        items = self.repo.analyses("Q-ORIGINAL-NA-000011", drafts=True, revealed=True)
        self.assertIn("content", items[0]["layers"]["l3_standard"])

    def test_analysis_content_is_not_searchable(self):
        self.assertEqual(self.repo.search("analysis", "两数和值", drafts=True), [])
        self.assertEqual(len(self.repo.search("analysis", "SOL-D1-STD", drafts=True)), 1)

    # ---------- 套路与变式 ----------

    def test_question_strategies_join_strategy_record(self):
        rows = self.repo.question_strategies("Q-ORIGINAL-NA-000001", drafts=True)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["link"]["strategy_id"], "STR-D1-ENG-LCM")
        self.assertEqual(rows[0]["strategy"]["title"], "工作总量取工期最小公倍数")

    def test_strategy_questions_filter_by_role(self):
        self.assertEqual(len(self.repo.strategy_questions("STR-D1-ENG-LCM", drafts=True)), 1)
        self.assertEqual(self.repo.strategy_questions("STR-D1-ENG-LCM", drafts=True, role="rejected"), [])

    def test_strategy_questions_hide_answers(self):
        row = self.repo.strategy_questions("STR-D1-ENG-LCM", drafts=True)[0]
        self.assertNotIn("correct_answer", row["question"])

    def test_variations_by_member(self):
        groups = self.repo.variations(member_kind="question", member_id="Q-ORIGINAL-NA-000011", drafts=True)
        self.assertEqual([item["id"] for item in groups], ["VAR-D1-DEMO-001"])
        self.assertEqual(self.repo.variations(member_kind="node", member_id="QR-NOPE-01-001", drafts=True), [])

    def test_variations_by_module(self):
        self.assertEqual(len(self.repo.variations(module="quantitative", drafts=True)), 1)
        self.assertEqual(self.repo.variations(module="data_analysis", drafts=True), [])

    # ---------- 索引一致性 ----------

    def test_derived_tables_follow_the_same_revision(self):
        with closing(self.repo._connect()) as conn:
            revision = json.loads(conn.execute("SELECT value FROM metadata WHERE key='revision'").fetchone()[0])
            slots = conn.execute("SELECT count(*) FROM paper_occurrences").fetchone()[0]
            analyses = conn.execute("SELECT count(*) FROM analysis_index").fetchone()[0]
            links = conn.execute("SELECT count(*) FROM question_strategy_index").fetchone()[0]
            members = conn.execute("SELECT count(*) FROM variation_members").fetchone()[0]
        self.assertGreaterEqual(revision, 1)
        self.assertEqual((slots, analyses, links, members), (3, 1, 1, 2))

    def test_refresh_without_changes_is_a_no_op(self):
        status = self.repo.refresh()
        self.assertFalse(status.updated)
        self.assertEqual(status.errors, ())

    def test_removing_a_slot_rewrites_the_derived_table(self):
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None)])
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper(
            question_ids=["Q-ORIGINAL-NA-000011"], sequence=["Q-ORIGINAL-NA-000011"],
            expected_slots=2, observed_slots=2)])
        status = self.repo.refresh()
        self.assertEqual(status.errors, ())
        self.assertTrue(status.updated)
        page = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["question_count"], 1)

    def test_invalid_sources_leave_the_previous_revision_intact(self):
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [occurrence(ordinal=0)])
        status = self.repo.refresh()
        self.assertTrue(status.errors)
        self.assertFalse(status.updated)
        self.assertEqual(self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)["total"], 3)


if __name__ == "__main__":
    unittest.main()
