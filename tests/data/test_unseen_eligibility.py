"""Rectification step 2: unseen eligibility and exposure isolation.

Unknown family never proves unseen, a content hash only proves
duplication, exposures are isolated by root/learner with unknown
(NULL) scope counting everywhere, and an empty unseen pool returns
None instead of falling back to ordinary practice.
"""
import tempfile
import unittest
from pathlib import Path

from xc.projections import proven_family_key, question_family_key
from xc.training import TrainingService


def question(qid, **extra):
    return dict(id=qid, revision=1, **extra)


class UnseenEligibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.training = TrainingService(Path(self.tmp.name) / "user.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_unknown_family_never_unseen(self):
        self.assertIsNone(question_family_key(question("Q1")))
        self.assertIsNone(proven_family_key(question("Q1", content_hash="h")))
        self.assertFalse(self.training.unseen_eligible("Q1"))
        self.assertFalse(self.training.unseen_eligible("Q1", "id:Q1"))
        self.assertEqual(self.training.unseen_reason(question("Q1")),
                         "unknown_family")

    def test_hash_only_proves_duplicate_not_unseen(self):
        self.assertEqual(question_family_key(question("Q1", content_hash="h")),
                         "hash:h")
        # Even with no exposure at all, hash-only identity cannot qualify.
        self.assertFalse(self.training.unseen_eligible("Q1", "hash:h"))
        self.assertEqual(
            self.training.unseen_reason(question("Q1", content_hash="h")),
            "unknown_family")

    def test_proven_family_eligible_until_exposed(self):
        q = question("Q1", family_id="F1", content_hash="h1", partition_roles=["reserved"])
        self.assertIsNone(self.training.unseen_reason(q, root_id="root-a"))
        self.training.record_exposure(
            "Q-OTHER", source="paper_browse", root_id="root-a",
            family_key="family:F1")
        self.assertEqual(self.training.unseen_reason(q, root_id="root-a"),
                         "seen_family")
        self.assertFalse(self.training.unseen_eligible(
            "Q1", "family:F1", root_id="root-a"))

    def test_same_content_new_id_excluded_by_hash(self):
        self.training.record_exposure(
            "Q-OLD", source="question_bank", root_id="root-a",
            family_key="hash:same")
        q = question("Q-NEW", family_id="F2", content_hash="same", partition_roles=["reserved"])
        self.assertEqual(self.training.unseen_reason(q, root_id="root-a"),
                         "seen_content")

    def test_root_and_learner_isolation_unknown_counts(self):
        self.training.record_exposure(
            "Q1", source="exam", root_id="root-a", learner_id="alice",
            family_key="family:F1")
        q = question("Q2", family_id="F1", partition_roles=["reserved"])
        # Same root+learner: seen. Other root or other learner: isolated.
        self.assertEqual(self.training.unseen_reason(
            q, root_id="root-a", learner_id="alice"), "seen_family")
        self.assertIsNone(self.training.unseen_reason(
            q, root_id="root-b", learner_id="alice"))
        self.assertIsNone(self.training.unseen_reason(
            q, root_id="root-a", learner_id="bob"))
        # Legacy unknown-scope exposure counts in every scope.
        self.training.record_exposure("Q3", source="legacy",
                                      family_key="family:F9")
        with self.training._connection() as conn:
            conn.execute("UPDATE question_exposures SET root_id=NULL,"
                         "learner_id=NULL WHERE question_id='Q3'")
        self.assertEqual(self.training.unseen_reason(
            question("Q4", family_id="F9", partition_roles=["reserved"]), root_id="root-b",
            learner_id="bob"), "seen_family")

    def test_revision_change_does_not_clear_exposure(self):
        self.training.record_exposure(
            "Q1", revision=1, source="training", root_id="root-a",
            family_key="family:F1")
        q = question("Q1", family_id="F1", partition_roles=["reserved"])
        q["revision"] = 2
        self.assertEqual(self.training.unseen_reason(q, root_id="root-a"),
                         "seen_question")

    def test_training_start_registers_exposure(self):
        q = dict(id="Q1", revision=1, question_type="single_choice",
                 options=[{"key": "A", "text": "a"}], correct_answer=["A"],
                 answer_status="provided", family_id="F1", partition_roles=["reserved"])
        self.training.start(q)
        self.assertIn("Q1", self.training.exposed_question_ids())
        self.assertEqual(self.training.unseen_reason(
            question("Q2", family_id="F1", partition_roles=["reserved"])), "seen_family")


if __name__ == "__main__":
    unittest.main()
