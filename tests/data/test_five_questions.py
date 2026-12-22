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
                    "INSERT INTO selection_sessions(id,question_id,question_revision,module,stage,"
                    "candidate_nodes,candidate_strategies,selection_status,selection_correct,"
                    "selection_active_ms,answer_correct,unseen) VALUES (?,?,1,'数量关系','completed',"
                    "'[]','[]','accepted',1,2000,?,1)", (f"sel{i}", f"Q{i}", int(i < 4)))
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
        self.assertEqual(by_key["timing"]["evidence"]["slowest_stage_by_median"], "selection")
        self.assertEqual(by_key["unseen"]["evidence"]["unseen_completed"], 5)
        self.assertEqual(by_key["unseen"]["evidence"]["legacy_unknown_sessions"], 1)
        self.assertEqual(result["assessable"], 5)

    def test_below_minimum_pending_no_rate(self):
        self.seed(4)
        result = self.service.five_questions(drafts=True)
        by_key = {i["key"]: i for i in result["items"]}
        self.assertEqual(by_key["recognition"]["status"], "待评估")
        self.assertIsNone(by_key["recognition"]["evidence"]["accuracy"])
        self.assertEqual(by_key["unseen"]["status"], "待评估")


if __name__ == "__main__":
    unittest.main()
