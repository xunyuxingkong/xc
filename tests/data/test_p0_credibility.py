"""P0-01/05/06 可信度回归：反馈后作答、延迟揭示、曝光未见资格。"""
import time
import unittest

from xc.learning.analytics import LearningAnalytics
from xc.learning.recognition import RecognitionService
from tests.data.test_selection_session import CHOICE, SelectionSessionTests


class P0CredibilityTests(SelectionSessionTests):
    def test_feedback_seen_answer_is_hinted_not_independent(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-A", "依据", drafts=True)
        attempt = self.service.begin_solve(sid, drafts=True, feedback_seen=True)
        review = self.service.submit_answer(sid, "A", 100, drafts=True)  # wrong
        self.assertFalse(review["answer_correct"])
        context = self.training.attempt_context(attempt)
        self.assertEqual(context["independent_answer"], 0)
        entry = LearningAnalytics(self.repo, self.training).method_mastery(
            drafts=True)["entries"][0]
        self.assertEqual((entry["submitted"], entry["correct"]), (1, 0))
        self.assertEqual((entry["independent"], entry["independent_correct"]), (0, 0))
        self.assertEqual(entry["hinted"], 1)
        self.assertIsNone(entry["independent_accuracy"])

    def test_no_feedback_answer_stays_independent(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-A", "依据", drafts=True)
        attempt = self.service.begin_solve(sid, drafts=True, feedback_seen=False)
        self.service.submit_answer(sid, "C", 100, drafts=True)
        self.assertEqual(self.training.attempt_context(attempt)["independent_answer"], 1)
        entry = LearningAnalytics(self.repo, self.training).method_mastery(
            drafts=True)["entries"][0]
        self.assertEqual((entry["independent"], entry["independent_correct"]), (1, 1))
        self.assertEqual(entry["independent_accuracy"], 1.0)

    def test_recognition_elapsed_not_hardcoded_zero(self):
        view = self.service.start(CHOICE, drafts=True)
        sid = view["session_id"]
        self.service.confirm_presented(sid)
        time.sleep(0.05)
        self.service.submit_recognition(sid, 0, "依据", drafts=True)
        with self.training._connection() as conn:
            elapsed = conn.execute(
                "SELECT elapsed_ms FROM recognition_events").fetchone()[0]
        self.assertGreaterEqual(elapsed, 40)

    def test_exposure_persists_and_blocks_unseen(self):
        # Step 2: unknown family cannot prove unseen; proven family can.
        self.assertFalse(self.training.unseen_eligible(CHOICE))
        self.assertTrue(self.training.unseen_eligible(CHOICE, "family:proven", partition_roles=["reserved"]))
        view = self.service.start(CHOICE, drafts=True)
        # Step 3/4: exposure on presentation (unshown case in step3 tests).
        self.service.confirm_presented(view["session_id"])
        self.assertFalse(self.training.unseen_eligible(CHOICE, "family:proven", partition_roles=["reserved"]))
        # 重启（新服务实例同库）仍排除；普通重练不受影响
        from xc.training import TrainingService
        reopened = TrainingService(self.training.database)
        self.assertFalse(reopened.unseen_eligible(CHOICE, "family:proven", partition_roles=["reserved"]))
        view = self.service.next_session("quantitative", drafts=True, unseen_only=True)
        self.assertTrue(view is None or view["question_id"] != CHOICE)

    def test_deferred_recognition_not_revealed_by_result_or_latest(self):
        service = RecognitionService(self.repo, self.training, lambda _: True)
        prompt = service.next_prompt("quantitative", drafts=True, mode="continuous")
        self.assertIsNotNone(prompt)
        result = service.submit(0, "依据", module="quantitative", drafts=True)
        self.assertTrue(result["deferred"])
        again = service.result(result["id"], drafts=True)
        self.assertTrue(again["deferred"])
        self.assertIsNone(again["correct"])
        latest = service.latest_unfinished("quantitative", drafts=True)
        self.assertTrue(latest is None or latest["id"] != result["id"])
        revealed = service.reveal_deferred(drafts=True)
        self.assertEqual(len(revealed), 1)
        self.assertIsNotNone(revealed[0]["correct"])


if __name__ == "__main__":
    unittest.main()
