"""A5-08 独立选法：同一会话串联辨型、选法与作答，偏差分列不互相抹除。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from random import Random

import yaml

from scripts.catalog import ROOT
from xc.learning.method_practice import IndependentSelectionService
from xc.repository import Repository
from xc.training import TrainingService
from tests.data.test_d1_fixture import strategy, strategy_link

CHOICE = "Q-ORIGINAL-NA-000011"   # correct C
NO_REC = "Q-ORIGINAL-NA-000002"   # calculation, answer 2


def write_jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items), encoding="utf-8")


def write_yaml(path, item):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")


class SelectionSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls._folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, cls.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        for sid, title, step in (("STR-A", "甲法", "先列和值分布"),
                                 ("STR-B", "乙法", "先逐个枚举"),
                                 ("STR-C", "丙法", "先套公式"),
                                 ("STR-D", "丁法", "先猜测")):
            write_yaml(cls.root / f"knowledge/learning/strategies/{sid}.yaml",
                       strategy(id=sid, title=title, steps=[step, "第二步"],
                                counterexamples=[{"id": f"CE-{sid}", "description": "失效情形",
                                                  "question_id": CHOICE}]))
        # Step 2: proven family comes from the B-partition registry.
        # CHOICE is an ordinary training question here; reserved
        # questions are fail-closed out of ordinary selection/short
        # practice, so only the unseen test re-registers it reserved.
        (cls.root / "knowledge/family-partition.json").write_text(
            json.dumps({"entries": [{"question_id": CHOICE,
                                     "family_id": "F-CHOICE", "partition": "training"}]}),
            encoding="utf-8")
        write_jsonl(cls.root / "questions/strategy_links/selection.jsonl", [
            strategy_link("QSL-S-1", CHOICE, strategy_id="STR-A", role="preferred"),
            strategy_link("QSL-S-2", CHOICE, strategy_id="STR-B", role="alternative"),
            strategy_link("QSL-S-3", CHOICE, strategy_id="STR-C", role="rejected",
                          applicability="inapplicable", matched_conditions=[]),
            strategy_link("QSL-S-4", CHOICE, strategy_id="STR-D", verification="unverified",
                          applicability="unverified", matched_conditions=[]),
            strategy_link("QSL-S-5", NO_REC, strategy_id="STR-D", verification="unverified",
                          applicability="unverified", matched_conditions=[]),
        ])

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def setUp(self):
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(self.root / f"data/user-{self.id().rsplit('.', 1)[-1]}.sqlite3")
        self.service = IndependentSelectionService(self.repo, self.training, lambda _: True, rng=Random(7))

    def start(self, question=CHOICE, recognize=True):
        view = self.service.start(question, drafts=True)
        sid = view["session_id"]
        self.service.confirm_presented(sid)
        row = self.service._row(sid)
        candidates = [tuple(i) for i in json.loads(row["candidate_nodes"])]
        correct = next(i for i, (nid, _) in enumerate(candidates) if nid == row["reference_node_id"])
        wrong = next(i for i in range(len(candidates)) if i != correct)
        result = self.service.submit_recognition(sid, correct if recognize else wrong,
                                                 "信号依据", drafts=True, confidence=2)
        return sid, result

    def counts(self):
        with self.training._connection() as conn:
            return (conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0],
                    conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0])

    def test_recognition_right_method_wrong_answer_right_keeps_deviation(self):
        sid, rec = self.start()
        self.assertTrue(rec["recognition_correct"])
        # 推荐前只见第一步，不见核验状态
        self.assertTrue(all(set(o) == {"strategy_id", "link_id", "solution_key", "first_step"} for o in rec["first_step_options"]))
        sel = self.service.submit_selection(sid, "STR-C", "觉得能套", drafts=True)
        self.assertEqual(sel["selection_status"], "rejected")
        self.assertFalse(sel["selection_correct"])
        review = self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["answer_correct"])
        self.assertEqual(review["deviations"], {"recognition": False, "selection": True, "execution": False})

    def test_method_right_calculation_wrong(self):
        sid, _ = self.start()
        sel = self.service.submit_selection(sid, "STR-A", "条件齐", drafts=True)
        self.assertTrue(sel["selection_correct"])
        review = self.service.submit_answer(sid, "A", 100, drafts=True, confirmed_reason="计算偏差")
        self.assertFalse(review["answer_correct"])
        self.assertEqual(review["deviations"], {"recognition": False, "selection": False, "execution": True})
        self.assertEqual(review["confirmed_reason"], "计算偏差")

    def test_multiple_accepted_and_unverified_never_wrong(self):
        for strategy_id, status, correct in (("STR-A", "accepted", True),
                                             ("STR-B", "accepted", True),
                                             ("STR-D", "unverified", None)):
            sid, _ = self.start()
            sel = self.service.submit_selection(sid, strategy_id, "依据", drafts=True)
            self.assertEqual(sel["selection_status"], status)
            self.assertEqual(sel["selection_correct"], correct)
            self.assertIn("效率", sel["efficiency_note"])

    def test_change_method_then_answer_right_records_both(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-C", "先试丙", drafts=True)
        attempt = self.service.begin_solve(sid, drafts=True)
        changed = self.service.set_actual_method(sid, "STR-B", drafts=True)
        self.assertTrue(changed["changed"])
        review = self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertEqual((review["initial_strategy_id"], review["actual_strategy_id"]), ("STR-C", "STR-B"))
        self.assertTrue(review["method_changed"])
        self.assertTrue(review["answer_correct"])
        self.assertTrue(review["deviations"]["selection"])
        self.assertEqual(self.training.attempt_context(attempt)["strategy_id"], "STR-B")

    def test_recognition_only_creates_no_attempt(self):
        sid, _ = self.start(recognize=False)
        review = self.service.finish_recognition_only(sid)
        self.assertEqual(review["stage"], "recognition_only")
        self.assertIsNone(review["attempt_id"])
        self.assertTrue(review["deviations"]["recognition"])
        self.assertEqual(self.counts(), (0, 1))

    def test_no_reliable_recommendation(self):
        sid, _ = self.start(NO_REC)
        sel = self.service.submit_selection(sid, "STR-D", "只有未核关系", drafts=True)
        self.assertTrue(sel["no_reliable_recommendation"])
        self.assertIsNone(sel["selection_correct"])
        review = self.service.submit_answer(sid, "2", 100, drafts=True)
        self.assertTrue(review["answer_correct"])
        self.assertIsNone(review["deviations"]["selection"])

    def test_duplicate_submits_and_restart_resume(self):
        sid, rec = self.start()
        again = self.service.submit_recognition(sid, 0, drafts=True)
        self.assertEqual(again["recognition_correct"], rec["recognition_correct"])
        self.service.submit_selection(sid, "STR-A", drafts=True)
        self.service.submit_selection(sid, "STR-B", drafts=True)  # 重复提交不改初选
        attempt = self.service.begin_solve(sid, drafts=True)
        self.assertEqual(self.service.begin_solve(sid, drafts=True), attempt)
        # 重启：新服务实例从 DB 恢复
        resumed_service = IndependentSelectionService(self.repo, TrainingService(self.training.database),
                                                    lambda _: True, rng=Random(1))
        resumed = resumed_service.resume(sid, drafts=True)
        self.assertEqual(resumed["stage"], "solving")
        self.assertEqual(resumed["attempt_id"], attempt)
        review = resumed_service.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["answer_correct"])
        self.assertEqual(resumed_service.submit_answer(sid, "A", 100, drafts=True)["answer_correct"], True)
        self.assertEqual(self.counts(), (1, 1))

    def test_recognition_deferred_until_review_and_feedback_hinted(self):
        view = self.service.start(CHOICE, drafts=True)
        sid = view["session_id"]
        self.service.confirm_presented(sid)
        row = self.service._row(sid)
        candidates = [tuple(i) for i in json.loads(row["candidate_nodes"])]
        correct = next(i for i, (nid, _) in enumerate(candidates)
                       if nid == row["reference_node_id"])
        result = self.service.submit_recognition(sid, correct, drafts=True, reveal=False)
        self.assertIsNone(result["recognition_correct"])
        self.assertIsNone(result["reference_node_id"])
        self.assertTrue(result["deferred"])
        self.service.submit_selection(sid, "STR-A", drafts=True)
        self.service.begin_solve(sid, drafts=True, feedback_seen=True)
        review = self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["recognition_correct"])
        self.assertTrue(review["hinted"])

    def test_finish_selection_only_no_attempt(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-C", drafts=True)
        review = self.service.finish_selection_only(sid)
        self.assertEqual(review["short_kind"], "first_step")
        self.assertIsNone(review["attempt_id"])
        self.assertTrue(review["deviations"]["selection"])
        self.assertEqual(self.counts(), (0, 1))
        with self.training._connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM review").fetchone()[0], 0)

    def test_change_method_records_reason(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-C", drafts=True)
        self.service.begin_solve(sid, drafts=True)
        self.service.set_actual_method(sid, "STR-B", drafts=True, reason="丙法条件不成立")
        review = self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertEqual(review["change_reason"], "丙法条件不成立")
        self.assertEqual(review["change_events"][0]["initial_strategy_id"], "STR-C")
        self.assertEqual(review["change_events"][0]["to_strategy_id"], "STR-B")

    def test_four_short_kinds_create_no_attempt_or_mistake(self):
        cases = (("recognition", None), ("conditions", "STR-A"),
                 ("first_step", "STR-B"), ("reject_misuse", "STR-C"))
        for kind, key in cases:
            view = self.service.start_short(CHOICE, kind, drafts=True)
            self.service.confirm_presented(view["short_id"])
            self.assertTrue(all(set(o) == {"key", "label"} for o in view["options"]))
            if key is None:
                row = self.service._short_row(view["short_id"])
                key = next(o["key"] for o in json.loads(row["options"]) if o["verdict"])
            result = self.service.submit_short(view["short_id"], key, "依据", drafts=True)
            self.assertTrue(result["correct"], kind)
            self.assertIsNone(result["attempt_id"])
            again = self.service.submit_short(view["short_id"], key, drafts=True)
            self.assertTrue(again["correct"], kind)
        self.assertEqual(self.counts(), (0, 0))
        with self.training._connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM review").fetchone()[0], 0)
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM short_practice_sessions").fetchone()[0], 4)

    def test_short_deferred_reveal_and_unverified_not_wrong(self):
        view = self.service.start_short(CHOICE, "first_step", drafts=True, reveal="deferred")
        self.service.confirm_presented(view["short_id"])
        result = self.service.submit_short(view["short_id"], "STR-D", drafts=True)
        self.assertTrue(result["deferred"])
        self.assertIsNone(result["explanation"])
        revealed = self.service.reveal_short(view["short_id"])
        self.assertIsNone(revealed["correct"])  # unverified never wrong
        self.assertIn("未核实", revealed["explanation"])
        with self.assertRaises(ValueError):
            self.service.start_short(NO_REC, "reject_misuse", drafts=True)

    def test_hinted_unseen_correct_not_independent_in_five_questions(self):
        # Service-level reproduction: hint then correct answer on an unseen
        # cohort question must not enter the independent denominator.
        from xc.learning.analytics import LearningAnalytics
        # Only a valid reserved entry may enter the unseen pool:
        # re-register CHOICE reserved on a fresh repository, then
        # restore the shared fixture for the remaining tests.
        partition = self.root / "knowledge/family-partition.json"
        original = partition.read_text(encoding="utf-8")
        partition.write_text(
            json.dumps({"entries": [{"question_id": CHOICE,
                                     "family_id": "F-CHOICE", "partition": "reserved"}]}),
            encoding="utf-8")
        self.addCleanup(partition.write_text, original, encoding="utf-8")
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.service = IndependentSelectionService(
            self.repo, self.training, lambda _: True, rng=Random(7))
        cohort = self.training.start_assessment_cohort(1)
        view = self.service.start(CHOICE, drafts=True, unseen=True, cohort_id=cohort)
        sid = view["session_id"]
        self.service.confirm_presented(sid)
        row = self.service._row(sid)
        candidates = [tuple(i) for i in json.loads(row["candidate_nodes"])]
        correct = next(i for i, (nid, _) in enumerate(candidates)
                       if nid == row["reference_node_id"])
        self.service.submit_recognition(sid, correct, "信号", drafts=True)
        self.service.submit_selection(sid, "STR-A", drafts=True)
        self.service.reveal_hint(sid, 1, drafts=True)
        review = self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["hinted"] and review["answer_correct"])
        self.assertEqual(review["outcome"], "completed")
        five = LearningAnalytics(self.repo, self.training).five_questions(drafts=True)
        q5 = {i["key"]: i for i in five["items"]}["unseen"]
        self.assertEqual(q5["evidence"]["independent_submitted"], 0)
        self.assertEqual(q5["evidence"]["hinted_submitted"], 1)
        self.assertEqual(q5["evidence"]["complete_independent_success"], 0)
        self.assertEqual(q5["evidence"]["eligible_total"], 1)
        self.assertEqual(q5["status"], "待评估")

    def test_hint_after_selection_marks_hinted(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-A", drafts=True)
        hint = self.service.reveal_hint(sid, 1, drafts=True)
        self.assertEqual(hint["level"], 1)
        review = self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["hinted"])


if __name__ == "__main__":
    unittest.main()
