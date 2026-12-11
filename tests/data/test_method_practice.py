"""D3-03 同法练习：只练已验证适用关系，提示与独立作答分开记录。"""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from random import Random

import yaml

from scripts.catalog import ROOT
from xc.learning.method_practice import MethodPracticeService, hint_levels
from xc.repository import Repository
from xc.training import TrainingService
from tests.data.test_d1_fixture import analysis, strategy, strategy_link, variation

STRATEGY = "STR-D1-FX-ENG"
CHOICE = "Q-ORIGINAL-NA-000011"
CALCULATION = "Q-ORIGINAL-NA-000001"
UNVERIFIED = "Q-ORIGINAL-NA-000002"
REJECTED = "Q-ORIGINAL-NA-000003"
DRIFTED = "Q-ORIGINAL-NA-000004"


def write_jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")


def write_yaml(path, item):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")


class MethodPracticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls._folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, cls.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        # 这道题已经修订到版本 2，它的关联记录仍停在版本 1：契约允许，练习不采用。
        source = cls.root / "questions/original/questions.jsonl"
        rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]
        for item in rows:
            if item["id"] == DRIFTED:
                item["revision"] = 2
        write_jsonl(source, rows)
        write_jsonl(cls.root / "questions/strategy_links/method-practice.jsonl", [
            strategy_link("QSL-MP-001", CHOICE),
            strategy_link("QSL-MP-002", CALCULATION, role="alternative"),
            strategy_link("QSL-MP-003", UNVERIFIED, verification="unverified", applicability="unverified",
                          matched_conditions=[]),
            strategy_link("QSL-MP-004", REJECTED, role="rejected", applicability="inapplicable",
                          matched_conditions=[]),
            strategy_link("QSL-MP-005", DRIFTED, question_revision=1),
        ])
        write_jsonl(cls.root / "questions/analyses/method-practice.jsonl", [
            analysis("ANA-MP-001", "SOL-MP-STD", "standard", question_id=CHOICE),
            analysis("ANA-MP-002", "SOL-MP-FAST", "shortcut", question_id=CHOICE,
                     layers={"l4_shortcut": {"content": "直接套用和值次数分布表。"}}),
            analysis("ANA-MP-003", "SOL-MP-ALT", "alternative", question_id=CHOICE,
                     layers={"l3_standard": {"content": "逐个和值枚举验证。"}}),
        ])
        write_yaml(cls.root / "knowledge/learning/strategies/STR-D1-FX-ENG.yaml", strategy())
        write_yaml(cls.root / "knowledge/learning/variations/VAR-D1-FX-001.yaml", variation())

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def setUp(self):
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(self.root / f"data/user-{self.id().rsplit('.', 1)[-1]}.sqlite3")
        self.service = MethodPracticeService(self.repo, self.training, lambda _: True, rng=Random(11))

    def answer_of(self, question):
        if question["question_type"] == "calculation":
            if question.get("grading"):
                return question["grading"]["answers"][0]
            return next(option["text"] for option in question["options"]
                        if option["key"] in question["correct_answer"])
        return question["correct_answer"][0]

    # ---------- 选材 ----------

    def test_only_verified_applicable_relations_are_offered(self):
        listed = self.service.strategies("quantitative", drafts=True)
        self.assertEqual([item["id"] for item in listed], [STRATEGY])
        self.assertEqual(listed[0]["question_count"], 2)
        self.assertEqual(self.service.strategies("verbal_reasoning", drafts=True), [])
        offered = set()
        for _ in range(6):
            view = self.service.next_question(STRATEGY, drafts=True)
            self.assertIsNotNone(view)
            offered.add(self.service.pending["question"]["id"])
        self.assertEqual(offered, {CHOICE, CALCULATION})

    def test_unverified_rejected_and_drifted_relations_never_enter(self):
        for question_id in (UNVERIFIED, REJECTED, DRIFTED):
            self.assertEqual(self.service.solutions(question_id, drafts=True), [])
        self.assertEqual({item["strategy_id"] for item in self.service.solutions(CHOICE, drafts=True)},
                         {STRATEGY})

    def test_published_only_view_has_no_strategy_content(self):
        self.assertEqual(self.service.strategies("quantitative", drafts=False), [])
        with self.assertRaises(KeyError):
            self.service.next_question(STRATEGY, drafts=False)

    def test_prompt_hides_answer_and_analysis_text(self):
        view = self.service.next_question(STRATEGY, drafts=True)
        question = self.service.pending["question"]
        self.assertEqual(set(view), {"strategy", "question", "body", "assets", "solutions", "draft"})
        self.assertTrue(view["draft"])
        self.assertNotIn("correct_answer", view["question"])
        self.assertNotIn("solutions", view["question"])
        self.assertNotIn(question["solutions"][0]["content"], view["body"])
        self.assertNotIn("和值次数分布表", view["body"])
        self.assertEqual(view["solutions"][0]["strategy_id"], STRATEGY)

    def test_active_exam_blocks_the_practice(self):
        self.service.can_practice = lambda _: False
        self.assertIsNone(self.service.next_question(STRATEGY, drafts=True))
        self.assertIsNone(self.service.unfinished(drafts=True))

    # ---------- 解法选择与提示 ----------

    def test_selection_is_recorded_only_when_the_learner_picks_it(self):
        self.service.next_question(STRATEGY, drafts=True)
        with self.assertRaisesRegex(ValueError, "没有经过验证"):
            self.service.begin("STR-NOT-VERIFIED", drafts=True)
        plain = self.service.begin(None, drafts=True)
        context = self.training.attempt_context(plain)
        self.assertEqual((context["practice_kind"], context["strategy_id"], context["hint_count"]), ("strategy", None, 0))
        with self.assertRaisesRegex(ValueError, "未选定解法"):
            self.service.reveal_hint(plain, 1, drafts=True)
        chosen = self.service.begin(STRATEGY, drafts=True)
        self.assertEqual(self.training.attempt_context(chosen)["strategy_id"], STRATEGY)

    def test_hints_come_from_the_strategy_and_are_counted_once(self):
        self.service.next_question(STRATEGY, drafts=True)
        attempt = self.service.begin(STRATEGY, drafts=True)
        strategy_record = self.repo.get("strategy", STRATEGY, drafts=True)
        expected = hint_levels(strategy_record)
        self.assertEqual([item["source_kind"] for item in expected],
                         ["strategy_condition", "strategy_condition", "strategy_exclusion",
                          "strategy_step", "strategy_step"])
        first = self.service.reveal_hint(attempt, 1, drafts=True)
        self.assertEqual(first["text"], strategy_record["conditions"][0])
        self.assertEqual(self.service.reveal_hint(attempt, 1, drafts=True)["text"], first["text"])
        self.assertEqual(self.training.attempt_context(attempt)["hint_count"], 1)
        self.service.reveal_hint(attempt, 2, drafts=True)
        self.assertEqual(self.training.attempt_context(attempt)["hint_count"], 2)
        self.assertEqual([item["level"] for item in self.service.revealed_hints(attempt, drafts=True)], [1, 2])
        with self.assertRaisesRegex(ValueError, "不存在"):
            self.service.reveal_hint(attempt, len(expected) + 1, drafts=True)
        self.assertNotIn("和值次数分布表", "".join(item["text"] for item in expected))

    def test_hinted_and_independent_answers_are_separate(self):
        self.service.next_question(STRATEGY, drafts=True)
        question = self.service.pending["question"]
        hinted = self.service.begin(STRATEGY, drafts=True)
        self.service.reveal_hint(hinted, 1, drafts=True)
        self.training.save_answer(hinted, self.answer_of(question), 100)
        self.assertTrue(self.training.submit(hinted)["correct"])
        result = self.service.result(hinted, drafts=True)
        self.assertTrue(result["correct"])
        self.assertEqual(result["hint_count"], 1)
        self.assertFalse(result["independent_answer"])

        self.service.next_question(STRATEGY, drafts=True)
        question = self.service.pending["question"]
        alone = self.service.begin(STRATEGY, drafts=True)
        self.training.save_answer(alone, self.answer_of(question), 100)
        self.training.submit(alone)
        result = self.service.result(alone, drafts=True)
        self.assertTrue(result["independent_answer"])

    def test_plain_practice_keeps_no_context_row(self):
        question = self.repo.get("question", CHOICE, drafts=True)
        attempt = self.training.start(question)
        self.assertIsNone(self.training.attempt_context(attempt))
        with self.assertRaisesRegex(ValueError, "不是同法练习"):
            self.training.record_hint(attempt, question_id=CHOICE, question_revision=1, strategy_id=STRATEGY,
                                      level=1, source_kind="strategy_step", source_ref="steps[0]")

    # ---------- 提交后的呈现 ----------

    def test_result_reveals_solutions_counterexamples_variations_and_back_to_study(self):
        for _ in range(6):
            self.service.next_question(STRATEGY, drafts=True)
            if self.service.pending["question"]["id"] == CHOICE:
                break
        else:
            self.fail("没有抽到带解析的题目")
        attempt = self.service.begin(STRATEGY, drafts=True)
        self.assertIsNone(self.service.result(attempt, drafts=True))
        self.training.save_answer(attempt, "A", 100)
        self.assertFalse(self.training.submit(attempt)["correct"])
        result = self.service.result(attempt, drafts=True)
        self.assertFalse(result["correct"])
        self.assertEqual([item["role"] for item in result["solutions"]], ["standard", "shortcut", "alternative"])
        self.assertEqual({layer["name"] for item in result["solutions"] for layer in item["layers"]},
                         {"l3_standard", "l4_shortcut"})
        self.assertEqual(result["counterexamples"][0]["id"], "CE-D1-FX-001")
        self.assertEqual([item["id"] for item in result["variations"]], ["VAR-D1-FX-001"])
        self.assertEqual(result["variations"][0]["relation"], "original")
        self.assertEqual({member["relation"] for member in result["variations"][0]["members"]},
                         {"counterexample", "variant"})
        self.assertEqual(result["back_to_study"]["node_id"], "QR-CMB-02-001")
        self.assertFalse(result["revision_drift"])
        self.assertIsNone(self.service.result(attempt, drafts=False))

    def test_unfinished_attempt_resumes_with_its_hints(self):
        self.service.next_question(STRATEGY, drafts=True)
        question = self.service.pending["question"]
        attempt = self.service.begin(STRATEGY, drafts=True)
        self.service.reveal_hint(attempt, 1, drafts=True)
        self.training.save_answer(attempt, self.answer_of(question), 50)
        self.service.discard()
        resumed = self.service.unfinished(drafts=True)
        self.assertEqual(resumed["attempt_id"], attempt)
        self.assertEqual(resumed["selection"], STRATEGY)
        self.assertEqual([item["level"] for item in resumed["hints"]], [1])
        self.assertEqual(self.service.pending["question"]["id"], question["id"])
        self.training.submit(attempt)
        self.assertIsNone(self.service.unfinished(drafts=True))

    # ---------- 迁移 ----------

    def test_upgrade_backs_up_once_and_keeps_old_attempts_unknown(self):
        with self.training._connection() as conn:
            conn.executescript("""DROP TABLE attempt_context;
                               DROP TABLE strategy_hint_events;
                               DELETE FROM xc_schema_migrations WHERE component='strategy_practice';
                               CREATE TABLE old_records (value TEXT);
                               INSERT INTO old_records VALUES ('kept');""")
        upgraded = TrainingService(self.training.database)
        backups = upgraded.database.parent / "upgrade-backups"
        backup, = backups.glob("*.sqlite3")
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM old_records").fetchone()[0], "kept")
        with upgraded._connection() as conn:
            self.assertEqual(conn.execute("SELECT version FROM xc_schema_migrations "
                                          "WHERE component='strategy_practice'").fetchone()[0], 1)
        TrainingService(upgraded.database)
        self.assertEqual(list(backups.glob("*.sqlite3")), [backup])


if __name__ == "__main__":
    unittest.main()
