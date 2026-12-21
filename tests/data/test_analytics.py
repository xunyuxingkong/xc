"""D3-04 学习统计：卷位考频、方法证据与样本不足口径。"""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import yaml

from scripts.catalog import ROOT
from xc.learning.analytics import LearningAnalytics
from xc.repository import Repository
from xc.training import TrainingService
from tests.data.test_d1_contract import occurrence, paper, strategy, strategy_link

CHOICE = "Q-ORIGINAL-NA-000011"
CALCULATION = "Q-ORIGINAL-NA-000001"
UNVERIFIED = "Q-ORIGINAL-NA-000002"
STRATEGY = "STR-D1-ENG-LCM"
PAPER_A = "PAPER-D1-DEMO-001"
PAPER_B = "PAPER-D1-ANALYTICS-002"


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.write_jsonl("questions/paper/analytics.jsonl", [
            paper(expected_slots=3),
            paper(id=PAPER_B, question_ids=[CHOICE, UNVERIFIED],
                  sequence=[CHOICE, UNVERIFIED], expected_slots=3, observed_slots=2,
                  exam_year=2025, variant_normalized="guokao", variant_raw="国考"),
        ])
        self.write_jsonl("questions/occurrence/analytics.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
            occurrence(id="OCC-D1-DEMO-001-003", slot_key="S003", ordinal=3, source_number="3",
                       question_id=CALCULATION, option_key_map={"A": "A"}, answer_in_paper=["A"]),
            occurrence(id="OCC-D1-ANALYTICS-002-001", paper_id=PAPER_B, slot_key="S001", ordinal=1,
                       answer_in_paper=["C"]),
            occurrence(id="OCC-D1-ANALYTICS-002-002", paper_id=PAPER_B, slot_key="S002", ordinal=2,
                       question_id=UNVERIFIED, option_key_map={"A": "A"}, answer_in_paper=["A"]),
        ])
        self.write_jsonl("questions/strategy_links/analytics.jsonl", [
            strategy_link(),
            strategy_link(id="QSL-ANALYTICS-002", question_id=CHOICE),
            strategy_link(id="QSL-ANALYTICS-003", question_id=UNVERIFIED,
                          verification="unverified", applicability="unverified", matched_conditions=[]),
        ])
        self.write_yaml(f"knowledge/learning/strategies/{STRATEGY}.yaml", strategy())
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        status = self.repo.refresh()
        self.assertEqual(status.errors, ())
        self.training = TrainingService(self.root / "data/user.sqlite3")
        self.service = LearningAnalytics(self.repo, self.training)

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    def write_yaml(self, relative, item):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")

    @staticmethod
    def answer_value(question, *, correct=True):
        if question["question_type"] == "calculation":
            if question.get("grading"):
                return question["grading"]["answers"][0] if correct else "9999"
            options = [option["text"] for option in question["options"]
                       if option["key"] in question["correct_answer"]]
            return options[0] if correct else "9999"
        if correct:
            return question["correct_answer"][0]
        return next(key for key in ("A", "B", "C", "D") if key not in question["correct_answer"])

    def answer(self, question_id, *, correct=True, strategy_context=None):
        question = self.repo.get("question", question_id, drafts=True)
        if strategy_context:
            identifier = self.training.start(question, strategy=strategy_context)
        else:
            identifier = self.training.start(question, retry=True)
        self.training.save_answer(identifier, self.answer_value(question, correct=correct), 1500)
        return identifier, self.training.submit(identifier)

    # ---------- 6.18 考频口径 ----------

    def test_slots_and_distinct_questions_are_counted_separately(self):
        view = self.service.exam_frequency(drafts=True)
        self.assertEqual((view["slots"], view["questions"], view["papers"]), (4, 3, 2))
        self.assertEqual(view["missing_slots"], 1)
        self.assertEqual(view["scope_slots"], 4)
        self.assertEqual(view["expected_slots"], 6)
        self.assertEqual(view["coverage"]["rate"], 5 / 6)
        self.assertEqual(view["paper_gaps"]["unregistered"], 1)
        self.assertTrue(view["has_gaps"])
        self.assertEqual(sum(item["slots"] for item in view["by_year"]), 4)
        self.assertEqual(sum(item["slots"] for item in view["by_region"]), 4)
        self.assertEqual(sum(item["slots"] for item in view["by_variant"]), 4)
        self.assertEqual(view["index_revision"], self.repo.revision())

    def test_external_gaps_and_unknown_totals(self):
        papers = [dict(id='A', expected_slots=135), dict(id='B', expected_slots=100)]
        self.repo.search = lambda *args, **kwargs: papers
        self.repo.paper_slots = lambda key, **kwargs: {
            'slots': [{'question': {'id': CHOICE}}] * (96 if key == 'A' else 77)}
        self.service._verified_strategies = lambda *args, **kwargs: []
        view = self.service.exam_frequency(drafts=True)
        self.assertEqual(view['missing_slots'], 0)
        self.assertEqual(view['paper_gaps']['unregistered'], 62)
        self.assertTrue(view['has_gaps'])
        self.assertEqual(view['coverage']['rate'], 173 / 235)
        for total, field in [(None, 'unknown_totals'), (75, 'inconsistent')]:
            papers[1]['expected_slots'] = total
            view = self.service.exam_frequency(drafts=True, module='quantitative')
            self.assertEqual(view['paper_gaps'][field], 1)
            self.assertIsNone(self.service.exam_frequency(drafts=True)['coverage'])

    def test_primary_and_related_counts_are_not_added_together(self):
        view = self.service.exam_frequency(drafts=True)
        primary = sum(item["slots"] for item in view["primary_nodes"])
        related = sum(item["slots"] for item in view["related_nodes"])
        self.assertEqual(primary + view["unclassified_slots"], view["slots"])
        self.assertGreaterEqual(view["slots"], related)

    def test_strategy_filter_uses_verified_relations_only(self):
        view = self.service.exam_frequency(drafts=True, strategy_id=STRATEGY)
        self.assertEqual((view["slots"], view["questions"]), (3, 2))
        self.assertEqual(view["scope_slots"], 4)
        self.assertIsNone(view["coverage"])
        self.assertEqual(view["strategies"][0]["strategy_id"], STRATEGY)
        self.assertNotIn(UNVERIFIED, [item["key"] for item in view["by_year"]])

    def test_year_and_region_filters(self):
        recent = self.service.exam_frequency(drafts=True, exam_year=2025)
        self.assertEqual((recent["papers"], recent["slots"], recent["questions"]), (1, 2, 2))
        self.assertEqual(self.service.exam_frequency(drafts=True, region_code="CN-SC")["slots"], 4)
        self.assertEqual(self.service.exam_frequency(drafts=True, exam_year=2019)["slots"], 0)

    def test_drafts_do_not_enter_the_published_view(self):
        published = self.service.exam_frequency(drafts=False)
        self.assertEqual((published["papers"], published["slots"]), (0, 0))

    def test_frequency_payload_never_exposes_an_answer(self):
        text = json.dumps(self.service.exam_frequency(drafts=True), ensure_ascii=False)
        for secret in ("correct_answer", "answer_in_paper", "option_key_map", "grading"):
            self.assertNotIn(secret, text)

    def test_sample_insufficiency_is_reported_not_scored_away(self):
        view = self.service.exam_frequency(drafts=True, exam_year=2019)
        self.assertFalse(view["sample"]["sufficient"])
        self.assertEqual(view["sample"]["total"], 0)
        self.assertIsNone(self.service.answer_stats()["first"]["accuracy"])

    # ---------- 作答、方法与事件 ----------

    def test_first_and_repeat_answers_are_separate(self):
        self.answer(CHOICE, correct=True)
        self.answer(CHOICE, correct=False)
        view = self.service.answer_stats(drafts=True)
        self.assertEqual((view["attempts"], view["questions"]), (2, 1))
        self.assertEqual((view["first"]["count"], view["repeat"]["count"]), (1, 1))
        self.assertEqual(view["first"]["accuracy"], 1.0)
        self.assertEqual(view["repeat"]["accuracy"], 0.0)
        self.assertEqual(view["elapsed"]["median_ms"], 1500)
        self.assertTrue(view["sample"]["sufficient"] is False)

    def test_method_mastery_uses_only_selected_solutions(self):
        self.answer(CALCULATION, correct=True)
        self.answer(CALCULATION, correct=True,
                    strategy_context={"strategy_id": STRATEGY, "link_id": "QSL-ANALYTICS-001"})
        view = self.service.method_mastery(drafts=True)
        self.assertEqual(len(view["entries"]), 1)
        entry = view["entries"][0]
        self.assertEqual((entry["attempts"], entry["submitted"], entry["correct"]), (1, 1, 1))
        self.assertEqual(entry["independent"], 1)
        self.assertEqual(view["legacy_unknown_attempts"], 1)

    def test_hinted_answer_is_not_counted_as_independent(self):
        identifier, _ = self.answer(CALCULATION, correct=True,
                                    strategy_context={"strategy_id": STRATEGY})
        # Hints can only be recorded before submission.
        with self.assertRaises(ValueError):
            self.training.record_hint(identifier, question_id=CALCULATION, question_revision=1,
                                      strategy_id=STRATEGY, level=2,
                                      source_kind="strategy_step", source_ref=STRATEGY)
        fresh = self.training.start(self.repo.get("question", CALCULATION, drafts=True),
                                    strategy={"strategy_id": STRATEGY})
        self.training.record_hint(fresh, question_id=CALCULATION, question_revision=1,
                                  strategy_id=STRATEGY, level=1,
                                  source_kind="strategy_condition", source_ref=STRATEGY)
        self.training.save_answer(fresh, self.answer_value(
            self.repo.get("question", CALCULATION, drafts=True)), 900)
        self.training.submit(fresh)
        entry = self.service.method_mastery(drafts=True)["entries"][0]
        self.assertEqual((entry["correct"], entry["independent"], entry["hinted"]), (2, 1, 1))
        self.assertEqual(entry["accuracy"], 1.0)
        # P0-01: 独立正确率=独立答对/独立提交，提示后提交不入分母。
        self.assertEqual(entry["independent_correct"], 1)
        self.assertEqual(entry["independent_accuracy"], 1.0)

    def test_reason_events_and_unknown_history(self):
        identifier, _ = self.answer(CHOICE, correct=False)
        self.answer(CHOICE, correct=False)
        self.training.set_reason(identifier, "  条件遗漏  ")
        view = self.service.reason_stats(drafts=True)
        self.assertEqual(view["reasons"], [{"reason_code": "条件遗漏", "count": 1}])
        self.assertEqual(view["unknown_attempts"], 1)
        self.assertFalse(view["sample"]["sufficient"])

    def test_recognition_keeps_identification_and_solving_apart(self):
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO recognition_events(id,question_id,question_revision,module,
                            candidate_nodes,selected_node_id,reference_node_id,reference_title,
                            verification,source_status,rationale,correct,elapsed_ms)
                            VALUES ('rec-1',?,1,'quantitative','[]',?,?,'参照','reviewed','draft','',1,800)""",
                         (CALCULATION, "QR-ENG-01-001", "QR-ENG-01-001"))
            conn.execute("""INSERT INTO recognition_events(id,question_id,question_revision,module,
                            candidate_nodes,selected_node_id,reference_node_id,reference_title,
                            verification,source_status,rationale,correct,elapsed_ms)
                            VALUES ('rec-2',?,1,'quantitative','[]',?,?,'参照','reviewed','draft','',0,900)""",
                         (CHOICE, "QR-TRV-01-002", "QR-CMB-02-001"))
        view = self.service.recognition_stats(drafts=True)
        self.assertEqual(view["entries"][0]["events"], 2)
        self.assertEqual(view["entries"][0]["correct"], 1)
        self.assertEqual(view["entries"][0]["answered"], 0)
        self.assertIsNone(view["entries"][0]["answer_accuracy"])

    def test_suggestions_are_evidence_only(self):
        identifier, _ = self.answer(CHOICE, correct=False)
        self.training.set_reason(identifier, "条件遗漏")
        items = self.service.suggestions(drafts=True)["items"]
        self.assertTrue(any(item["kind"] == "高频主考点" for item in items))
        self.assertTrue(any(item["kind"] == "错因" for item in items))
        self.assertTrue(all("sample" in item and "evidence" in item for item in items))

    def test_drill_stats_count_skipped_items(self):
        with self.training._connection() as conn:
            conn.execute("""INSERT INTO drill_sets(id,source_kind,source_id,title,module)
                            VALUES ('set-1','paper',?,'本卷题集','quantitative')""", (PAPER_A,))
            conn.executemany("""INSERT INTO drill_items(set_id,position,question_id,question_revision,gradable,state)
                                VALUES ('set-1',?,?,1,1,?)""",
                             [(1, CHOICE, "answered"), (2, CALCULATION, "skipped")])
        view = self.service.drill_stats(module="quantitative")
        self.assertEqual((view["sets_count"], view["items"], view["answered"], view["skipped"]), (1, 2, 1, 1))

    def test_learning_stats_component_is_recorded(self):
        with closing(sqlite3.connect(self.training.database)) as conn, conn:
            row = conn.execute("SELECT version FROM xc_schema_migrations WHERE component='learning_stats'").fetchone()
        self.assertEqual(row, (1,))


if __name__ == "__main__":
    unittest.main()
