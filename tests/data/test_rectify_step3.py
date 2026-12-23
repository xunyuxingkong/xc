"""整改第3步: 首页薄弱独立资格 + 题面展示才曝光/计时, 缺图禁判分。"""
import tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from xc.training import TrainingService
from tests.data.test_selection_session import CHOICE
from tests.data.test_selection_session import SelectionSessionTests as _Base

def row(i, correct, node="QR-W", family=None, hint=0, indep=1):
    return dict(question_id=f"Q{i}", module="quantitative", status="published",
                correct=correct, elapsed_ms=100,
                submitted_at=f"2026-12-10 0{i}:00:00", primary_node_id=node,
                family_key=family, hint_count=hint, independent_answer=indep)

class HomeWeaknessTests(unittest.TestCase):
    def stats(self, rows):
        with tempfile.TemporaryDirectory() as d:
            s = TrainingService(Path(d)/"u.sqlite3")
            with patch.object(s, "history", return_value=rows):
                return {i["node_id"]: i for i in s.knowledge_statistics(module="quantitative")}
    def test_single_family_repeats_never_weak(self):
        st = self.stats([row(i, False, family="family:A") for i in range(5)])["QR-W"]
        self.assertEqual((st["independent_families"], st["wrong_families"],
                          st["repeat_attempts"]), (1, 1, 4))
        self.assertFalse(st["sample_sufficient"])
    def test_all_correct_five_families_not_weak(self):
        st = self.stats([row(i, True, family=f"family:F{i}") for i in range(5)])["QR-W"]
        self.assertFalse(st["sample_sufficient"]); self.assertIn("无独立错误", st["pending_reason"])
    def test_hinted_and_unknown_wrong_never_weak(self):
        rows = [row(i, True, family=f"family:F{i}") for i in range(5)]
        rows += [row(5, False, family="family:F0", hint=1, indep=0),
                 row(6, False, family=None, hint=None, indep=None)]
        st = self.stats(rows)["QR-W"]
        self.assertEqual((st["wrong_families"], st["hinted_wrong_families"],
                          st["unknown_attempts"]), (0, 1, 1))
        self.assertFalse(st["sample_sufficient"])
    def test_real_independent_weakness(self):
        st = self.stats([row(i, i > 0, family=f"family:F{i}") for i in range(5)])["QR-W"]
        self.assertTrue(st["sample_sufficient"])
        self.assertEqual(st["independent_accuracy"], 0.8)

class PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): _Base.setUpClass.__func__(cls)
    @classmethod
    def tearDownClass(cls): _Base.tearDownClass.__func__(cls)
    def setUp(self):
        _Base.setUp(self)
        # unique DB per subclass (parent setUp keys by method name only)
        from xc.training import TrainingService
        from xc.learning.method_practice import IndependentSelectionService
        from random import Random
        self.training = TrainingService(self.root / f"data/user-step3-{self.id().rsplit('.',1)[-1]}.sqlite3")
        self.service = IndependentSelectionService(self.repo, self.training, lambda _: True, rng=Random(7))
    def exposures(self):
        with self.training._connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM question_exposures").fetchone()[0]
    def test_unshown_cancel_no_exposure_no_timing(self):
        view = self.service.start(CHOICE, drafts=True); sid = view["session_id"]
        self.assertEqual(self.exposures(), 0)
        self.assertEqual(self.service.stage_timing(sid)["timing_status"], "unknown")
        with self.assertRaises(ValueError):
            self.service.submit_recognition(sid, 0, drafts=True)
        self.service.abandon_session(sid, outcome="skipped")
        self.assertEqual(self.exposures(), 0)
    def test_missing_image_contacted_no_active_no_judging_then_operable(self):
        view = self.service.start(CHOICE, drafts=True); sid = view["session_id"]
        self.service.confirm_presented(sid, operable=False)
        self.assertEqual(self.exposures(), 1)  # stem seen = contacted
        time.sleep(0.03)
        timing = self.service.stage_timing(sid)
        self.assertEqual(timing["active_ms"], 0)
        self.assertGreaterEqual(timing["unavailable_ms"], 20)
        with self.assertRaises(ValueError):
            self.service.submit_recognition(sid, 0, drafts=True)
        self.service.confirm_presented(sid, operable=True)  # image fixed
        self.service.confirm_presented(sid, operable=True)  # re-entry idempotent
        self.assertEqual(self.exposures(), 1)
        time.sleep(0.03)
        self.assertGreaterEqual(self.service.stage_timing(sid)["active_ms"], 20)
        self.service.submit_recognition(sid, 0, drafts=True)
if __name__ == "__main__":
    unittest.main()
