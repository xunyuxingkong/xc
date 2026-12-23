"""v5.2.1 S1: P0-06 unseen family, P0-03 exact link, R16 weak basis."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xc.training import TrainingService
from tests.data.test_d1_fixture import strategy_link
from tests.data.test_selection_session import CHOICE, SelectionSessionTests, write_jsonl


class V521S1Tests(SelectionSessionTests):
    def test_unseen_excludes_same_family_new_id_and_legacy_attempt(self):
        self.training.record_exposure("Q-OLD", source="recognition",
                                      family_key="hash:same-content")
        self.assertFalse(self.training.unseen_eligible("Q-NEW-ID", "hash:same-content"))
        # Step 2: hash-only identity proves duplication, never unseen.
        self.assertFalse(self.training.unseen_eligible("Q-OTHER", "hash:other"))
        self.assertTrue(self.training.unseen_eligible("Q-OTHER", "family:proven", partition_roles=["reserved"]))
        # Legacy attempt without exposure row still disqualifies.
        with self.training._connection() as conn:
            conn.execute("INSERT INTO attempts(id,question_id,revision,snapshot) "
                         "VALUES ('a1','Q-LEGACY',1,'{}')")
        self.assertFalse(self.training.unseen_eligible("Q-LEGACY"))

    def test_unseen_empty_pool_never_falls_back(self):
        # Expose the only proven family; every other question has unknown
        # family, so the unseen pool is empty and returns None.
        self.training.record_exposure("Q-OLD", source="recognition",
                                      family_key="family:F-CHOICE")
        view = self.service.next_session("quantitative", drafts=True,
                                         unseen_only=True)
        self.assertIsNone(view)

    def test_selection_binds_exact_link_and_change_keeps_both(self):
        sid, rec = self.start()
        options = {o["link_id"]: o for o in rec["first_step_options"] if o["link_id"]}
        self.assertIn("QSL-S-1", options)
        sel = self.service.submit_selection(sid, "QSL-S-2", "选乙法关系", drafts=True)
        self.assertEqual(sel["initial_strategy_id"], "STR-B")
        self.service.begin_solve(sid, drafts=True)
        changed = self.service.set_actual_method(sid, "QSL-S-1", drafts=True, reason="换甲法")
        self.assertTrue(changed["changed"])
        self.assertEqual((changed["initial_link_id"], changed["actual_link_id"]),
                         ("QSL-S-2", "QSL-S-1"))
        review = self.service.review(sid)
        self.assertEqual((review["initial_link_id"], review["actual_link_id"]),
                         ("QSL-S-2", "QSL-S-1"))
        self.assertTrue(review["method_changed"])

    def test_same_strategy_two_solutions_not_first_row(self):
        extra = self.root / "questions/strategy_links/extra.jsonl"
        write_jsonl(extra, [strategy_link(
            "QSL-S-6", CHOICE, strategy_id="STR-A",
            role="rejected", applicability="inapplicable", matched_conditions=[])])
        try:
            self.assertEqual(self.repo.refresh().errors, ())
            sid, _ = self.start()
            sel = self.service.submit_selection(sid, "QSL-S-6", "选冲突关系", drafts=True)
            # Exact link retained; conflicting verdicts stay unknown (P0-04).
            self.assertEqual(sel["selection_status"], "unverified")
            self.assertIsNone(sel["selection_correct"])
            self.assertEqual(self.service.review(sid)["initial_link_id"], "QSL-S-6")
        finally:
            extra.unlink()
            self.repo.refresh()

    def test_r16_repeats_and_all_correct_never_weak(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = TrainingService(Path(temporary) / "user.sqlite3")
            rows = [dict(question_id="Q-SAME", module="quantitative", status="published",
                         correct=True, elapsed_ms=100, submitted_at=f"2026-12-10 0{i}:00:00",
                         primary_node_id="QR-REPEAT", family_key="family:SAME",
                         hint_count=0, independent_answer=1) for i in range(5)]
            rows += [dict(question_id=f"Q-F{i}", module="quantitative", status="published",
                          correct=i > 0, elapsed_ms=100,
                          submitted_at=f"2026-12-11 0{i}:00:00",
                          primary_node_id="QR-WEAK", family_key=f"family:F{i}",
                          hint_count=0, independent_answer=1) for i in range(5)]
            with patch.object(service, "history", return_value=rows):
                stats = {i["node_id"]: i for i in service.knowledge_statistics(
                    module="quantitative")}
            repeat = stats["QR-REPEAT"]
            self.assertEqual((repeat["attempts"], repeat["independent_families"]), (5, 1))
            self.assertFalse(repeat["sample_sufficient"])
            weak = stats["QR-WEAK"]
            self.assertEqual((weak["independent_families"], weak["wrong_families"]), (5, 1))
            self.assertTrue(weak["sample_sufficient"])


if __name__ == "__main__":
    unittest.main()
