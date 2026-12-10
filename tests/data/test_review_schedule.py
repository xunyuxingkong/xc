"""Review scheduling with isolated learning records and local dates."""
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from xc.training import TrainingService


class ReviewScheduleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = TrainingService(Path(self.temp.name) / 'user.sqlite3')

    def wrong_attempt(self):
        question = {'id': 'Q-TEST', 'revision': 1, 'module': 'quantitative', 'status': 'draft',
                    'question_type': 'single_choice', 'correct_answer': ['A'], 'solutions': []}
        attempt = self.service.start(question)
        self.service.save_answer(attempt, 'B', 1000)
        self.assertFalse(self.service.submit(attempt)['correct'])
        return attempt

    def test_custom_intervals_are_persisted_and_applied(self):
        self.service.set_review_intervals([2, 5, 9])
        attempt = self.wrong_attempt()
        item = self.service.review_items(drafts=True)[0]
        self.assertEqual(item['due'], (date.today() + timedelta(days=2)).isoformat())
        self.service.review(attempt, True)
        self.assertEqual(self.service.review_items(drafts=True)[0]['due'],
                         (date.today() + timedelta(days=5)).isoformat())
        self.service.review(attempt, False)
        self.assertEqual(self.service.review_items(drafts=True)[0]['due'],
                         (date.today() + timedelta(days=2)).isoformat())
        reopened = TrainingService(self.service.database)
        self.assertEqual(reopened.review_intervals(), [2, 5, 9])

    def test_pausing_is_reversible_and_excluded_from_due_list(self):
        attempt = self.wrong_attempt()
        with self.service._connection() as conn:
            conn.execute("UPDATE review SET due=date('now','localtime') WHERE attempt_id=?", (attempt,))
        self.assertEqual(len(self.service.review_items(drafts=True, due_only=True)), 1)
        self.service.set_review_active(attempt, False)
        self.assertEqual(self.service.review_items(drafts=True), [])
        self.assertEqual(self.service.review_items(drafts=True, due_only=True, include_paused=True), [])
        self.assertFalse(self.service.review_items(drafts=True, include_paused=True)[0]['active'])
        with self.assertRaises(ValueError):
            self.service.review(attempt, True)
        self.service.set_review_active(attempt, True)
        self.assertEqual(len(self.service.review_items(drafts=True, due_only=True)), 1)

    def test_invalid_policy_does_not_replace_previous_setting(self):
        self.service.set_review_intervals([1, 3, 7])
        for invalid in ([], [3, 1], [1, 1], [True], [0], [3651], [1.5]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.service.set_review_intervals(invalid)
            self.assertEqual(self.service.review_intervals(), [1, 3, 7])

    def test_mastered_item_can_be_restored_without_losing_history(self):
        attempt = self.wrong_attempt()
        self.service.set_reason(attempt, '条件遗漏')
        self.service.set_review_mastered(attempt)
        self.assertEqual(self.service.review_items(drafts=True), [])
        item = self.service.review_items(drafts=True, include_paused=True)[0]
        self.assertEqual(item['state'], 'mastered')
        self.service.set_review_active(attempt, True)
        item = self.service.review_items(drafts=True)[0]
        self.assertEqual(item['state'], 'active')
        self.assertEqual(item['reason'], '条件遗漏')


if __name__ == '__main__':
    unittest.main()
