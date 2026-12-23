"""Rectification step 5: engineering checks, panel cache, result scope."""
import tempfile
import unittest
from pathlib import Path
from random import Random

from xc.learning.recognition import RecognitionService
from xc.training import TrainingService
from tests.data.test_selection_session import CHOICE, SelectionSessionTests


class _Base(SelectionSessionTests):
    @classmethod
    def setUpClass(cls):
        SelectionSessionTests.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        SelectionSessionTests.tearDownClass.__func__(cls)

    def setUp(self):
        SelectionSessionTests.setUp(self)
        from xc.learning.method_practice import IndependentSelectionService
        self.training = TrainingService(
            self.root / f"data/user-step5-{self.id().rsplit('.', 1)[-1]}.sqlite3")
        self.service = IndependentSelectionService(
            self.repo, self.training, lambda _: True, rng=Random(7))

    def result_exposures(self):
        with self.training._connection() as conn:
            return [tuple(r) for r in conn.execute(
                "SELECT entry_point,shown_scope FROM question_exposures "
                "WHERE shown_scope IN ('analysis','answer') ORDER BY id")]


class ResultScopeTests(_Base):
    def test_finish_selection_only_upgrades_scope_once(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-A", "依据", drafts=True)
        self.service.finish_selection_only(sid)
        self.service.finish_selection_only(sid)  # replay: no duplicate
        self.assertEqual(self.result_exposures(),
                         [("selection_result", "analysis")])
        self.assertFalse(self.service.session_is_locked(sid))
        self.service.can_practice = lambda _: False
        self.assertTrue(self.service.session_is_locked(sid))
        self.assertTrue(self.service.session_is_locked("gone"))

    def test_submit_answer_upgrades_scope_once(self):
        sid, _ = self.start()
        self.service.submit_selection(sid, "STR-A", "依据", drafts=True)
        self.service.submit_answer(sid, "C", 100, drafts=True)
        self.service.submit_answer(sid, "C", 100, drafts=True)  # replay
        rows = self.result_exposures()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "practice_result")
        self.assertIn(rows[0][1], ("analysis", "answer"))

    def test_short_deferred_records_nothing_until_reveal(self):
        view = self.service.start_short(CHOICE, "first_step", drafts=True,
                                        reveal="deferred")
        self.service.confirm_presented(view["short_id"])
        result = self.service.submit_short(view["short_id"], "STR-A",
                                           drafts=True)
        self.assertTrue(result["deferred"])
        self.assertEqual(self.result_exposures(), [])
        self.service.reveal_short(view["short_id"])
        self.service.reveal_short(view["short_id"])
        self.assertEqual(self.result_exposures(),
                         [("short_result", "analysis")])
        self.service.can_practice = lambda _: False
        self.assertTrue(self.service.short_is_locked(view["short_id"]))

    def test_recognition_result_scope_and_lock_check(self):
        service = RecognitionService(self.repo, self.training,
                                     lambda _: True, rng=Random(11))
        service.next_prompt("quantitative", drafts=True, mode="continuous")
        question, candidates, _ = service.pending
        choice = next(i for i, (key, _) in enumerate(candidates)
                      if key == question["primary_node_id"])
        deferred = service.submit(choice, "", module="quantitative",
                                  drafts=True)
        self.assertTrue(deferred["deferred"])
        self.assertEqual(self.result_exposures(), [])  # not yet revealed
        revealed = service.reveal_deferred(drafts=True)
        self.assertEqual(len(revealed), 1)
        service.result(revealed[0]["id"], drafts=True)  # reload: no dup
        self.assertEqual(self.result_exposures(),
                         [("recognition_result", "analysis")])
        self.assertFalse(service.question_is_locked(question["id"]))
        service.can_practice = lambda _: False
        self.assertTrue(service.question_is_locked(question["id"]))


class RecordResultExposureTests(unittest.TestCase):
    def test_dedupe_and_scope_validation(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        training = TrainingService(Path(tmp.name) / "user.sqlite3")
        self.assertTrue(training.record_result_exposure(
            "Q1", entry_point="x_result", shown_scope="analysis"))
        self.assertFalse(training.record_result_exposure(
            "Q1", entry_point="x_result", shown_scope="analysis"))
        self.assertTrue(training.record_result_exposure(
            "Q1", entry_point="x_result", shown_scope="answer"))
        with self.assertRaises(ValueError):
            training.record_result_exposure(
                "Q1", entry_point="x_result", shown_scope="options")


if __name__ == "__main__":
    unittest.main()
