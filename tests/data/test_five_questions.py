"""S3 个人五问：证据不足待评估，每问独立分母。"""
import json
import tempfile
import unittest
from pathlib import Path

from xc.learning.analytics import LearningAnalytics
from xc.training import TrainingService


class FiveQuestionsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.training = TrainingService(Path(temporary.name) / "user.sqlite3")
        self.service = LearningAnalytics(None, self.training)

    def seed(self, n=5):
        with self.training._connection() as conn:
            for i in range(n):
                conn.execute(
                    "INSERT INTO recognition_events(id,question_id,question_revision,module,"
                    "candidate_nodes,selected_node_id,reference_node_id,reference_title,"
                    "verification,source_status,rationale,correct,elapsed_ms,active_ms,paused_ms)"
                    " VALUES (?,?,1,'数量关系','[]','A','A','t','reviewed','published','',?,1000,1000,100)",
                    (f"r{i}", f"Q{i}", int(i < 4)))
                conn.execute(
                    "INSERT INTO short_practice_sessions(id,question_id,question_revision,module,"
                    "kind,stage,options,choice,correct) VALUES (?,?,1,'数量关系','conditions',"
                    "'submitted','[]','x',?)", (f"s{i}", f"Q{i}", int(i < 3)))
                conn.execute(
                    "INSERT INTO attempts(id,question_id,revision,snapshot,correct,active_ms,"
                    "submitted_at) VALUES (?,?,1,'{}',?,3000,CURRENT_TIMESTAMP)",
                    (f"att{i}", f"Q{i}", int(i < 4)))
                conn.execute(
                    "INSERT INTO selection_sessions(id,question_id,question_revision,module,stage,"
                    "candidate_nodes,candidate_strategies,recognition_event_id,recognition_correct,"
                    "selection_status,selection_correct,selection_active_ms,attempt_id,"
                    "answer_correct,unseen,outcome) VALUES (?,?,1,'数量关系','completed',"
                    "'[]','[]',?,1,'accepted',1,2000,?,?,1,'completed')",
                    (f"sel{i}", f"Q{i}", f"r{i}", f"att{i}", int(i < 4)))
            # legacy session: unseen NULL must not count as unseen
            conn.execute(
                "INSERT INTO selection_sessions(id,question_id,question_revision,module,stage,"
                "candidate_nodes,candidate_strategies,answer_correct) VALUES "
                "('old','QOLD',1,'数量关系','completed','[]','[]',1)")

    def test_empty_all_pending(self):
        result = self.service.five_questions(drafts=True)
        self.assertEqual(result["pending"], 5)
        self.assertTrue(all(i["conclusion"] is None for i in result["items"]))

    def test_sufficient_evidence(self):
        self.seed(5)
        result = self.service.five_questions(drafts=True)
        by_key = {i["key"]: i for i in result["items"]}
        self.assertEqual(by_key["recognition"]["evidence"]["accuracy"], 0.8)
        self.assertEqual(by_key["conditions"]["evidence"]["short_accuracy"], 0.6)
        self.assertEqual(by_key["selection"]["evidence"]["accepted_rate"], 1.0)
        self.assertEqual(by_key["timing"]["evidence"]["slowest_stage_by_median"], "solving")
        self.assertEqual(by_key["unseen"]["evidence"]["independent_submitted"], 5)
        self.assertEqual(by_key["unseen"]["evidence"]["legacy_unknown_sessions"], 1)
        self.assertEqual(result["assessable"], 5)

    def test_below_minimum_pending_no_rate(self):
        self.seed(4)
        result = self.service.five_questions(drafts=True)
        by_key = {i["key"]: i for i in result["items"]}
        self.assertEqual(by_key["recognition"]["status"], "待评估")
        self.assertIsNone(by_key["recognition"]["evidence"]["accuracy"])
        self.assertEqual(by_key["unseen"]["status"], "待评估")

    def _cohort_sessions(self, rows, eligible=5):
        cohort = self.training.start_assessment_cohort(eligible, module="数量关系")
        with self.training._connection() as conn:
            for i, (hinted, answer, outcome, sel_status, sel_correct, rec_correct) in enumerate(rows):
                conn.execute(
                    "INSERT INTO selection_sessions(id,question_id,question_revision,module,stage,"
                    "candidate_nodes,candidate_strategies,recognition_correct,selection_status,"
                    "selection_correct,hinted,answer_correct,unseen,cohort_id,outcome) VALUES "
                    "(?,?,1,'数量关系','completed','[]','[]',?,?,?,?,?,1,?,?)",
                    (f"c{i}", f"CQ{i}", rec_correct, sel_status, sel_correct, hinted,
                     answer, cohort, outcome))
        return cohort

    def _unseen(self):
        result = self.service.five_questions(drafts=True)
        return {i["key"]: i for i in result["items"]}["unseen"]

    def test_all_hinted_correct_is_not_independent(self):
        self._cohort_sessions([(1, 1, "completed", "accepted", 1, 1)] * 5)
        q5 = self._unseen()
        ev = q5["evidence"]
        self.assertEqual(q5["status"], "待评估")
        self.assertEqual((ev["independent_correct"], ev["independent_submitted"]), (0, 0))
        self.assertEqual((ev["complete_independent_success"], ev["eligible_total"]), (0, 5))
        self.assertEqual((ev["final_correct"], ev["hinted_submitted"]), (5, 5))
        self.assertIsNone(ev["accuracy"])

    def test_mixed_unfinished_keeps_denominator(self):
        self._cohort_sessions([
            (0, 1, "completed", "accepted", 1, 1),
            (0, 1, "completed", "accepted", 1, 1),
            (0, 0, "completed", "accepted", 1, 1),
            (0, None, "skipped", None, None, None),
            (0, None, "exited", None, None, None)])
        ev = self._unseen()["evidence"]
        self.assertEqual((ev["independent_correct"], ev["independent_submitted"]), (2, 3))
        self.assertEqual((ev["complete_independent_success"], ev["eligible_total"]), (2, 5))
        self.assertEqual((ev["unfinished"], ev["skipped"], ev["exited"]), (2, 1, 1))

    def test_rejected_selection_answer_correct_not_complete(self):
        self._cohort_sessions([(0, 1, "completed", "rejected", 0, 1)], eligible=1)
        ev = self._unseen()["evidence"]
        self.assertEqual((ev["independent_correct"], ev["independent_submitted"]), (1, 1))
        self.assertEqual((ev["complete_independent_success"], ev["eligible_total"]), (0, 1))

    def test_same_question_recognition_not_assessable(self):
        with self.training._connection() as conn:
            for i in range(5):
                conn.execute(
                    "INSERT INTO recognition_events(id,question_id,question_revision,module,"
                    "candidate_nodes,selected_node_id,reference_node_id,reference_title,"
                    "verification,source_status,rationale,correct,elapsed_ms,active_ms) VALUES "
                    "(?,'same',1,'数量关系','[]','A','A','t','reviewed','published','',?,1000,1000)",
                    (f"same{i}", int(i < 4)))
        result = self.service.five_questions(drafts=True)
        q1 = {i["key"]: i for i in result["items"]}["recognition"]
        self.assertEqual(q1["status"], "待评估")
        self.assertEqual(q1["evidence"]["distinct_questions"], 1)
        self.assertEqual(q1["evidence"]["events"], 5)
        self.assertIsNone(q1["evidence"]["accuracy"])

    def test_conflicting_selection_excluded(self):
        self.seed(5)
        with self.training._connection() as conn:
            conn.execute("UPDATE selection_sessions SET hinted=1, selection_correct=0 "
                         "WHERE unseen=1")
        result = self.service.five_questions(drafts=True)
        by_key = {i["key"]: i for i in result["items"]}
        self.assertEqual(by_key["selection"]["evidence"]["conflicts"], 5)
        self.assertEqual(by_key["selection"]["evidence"]["judged"], 0)
        self.assertEqual(by_key["unseen"]["evidence"]["independent_submitted"], 0)
        self.assertEqual(by_key["unseen"]["status"], "待评估")

    def test_migration_idempotent_and_legacy_unknown(self):
        # Re-opening the same DB re-runs migration without error or backfill.
        again = TrainingService(self.training.database)
        with again._connection() as conn:
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            sel_cols = {r[1] for r in conn.execute("PRAGMA table_info(selection_sessions)")}
            exp_cols = {r[1] for r in conn.execute("PRAGMA table_info(question_exposures)")}
        self.assertIn("assessment_cohorts", tables)
        self.assertTrue({"cohort_id", "outcome", "exited_at"} <= sel_cols)
        self.assertTrue({"root_id", "learner_id", "entry_point", "shown_scope"} <= exp_cols)
        self.seed(1)
        ev = self._unseen()["evidence"]
        self.assertEqual(ev["legacy_unknown_sessions"], 1)


if __name__ == "__main__":
    unittest.main()
