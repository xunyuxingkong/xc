"""Rectification step 4: partition role gate, exam lock drills,
multi-solution identity, all-entry exposure."""
import json
import tempfile
import unittest
from pathlib import Path

from xc.drills import DrillService
from xc.repository import Repository
from xc.training import TrainingService


def q(qid, **extra):
    return dict(id=qid, revision=1, **extra)


class PartitionGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.training = TrainingService(Path(self.tmp.name) / "user.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def test_only_reserved_enters_unseen_pool(self):
        for role in ("teaching", "training", "counterexample",
                     "excluded_unknown", "pending", None):
            reason = self.training.unseen_reason(q(
                "Q1", family_id="F1", partition_roles=[role]))
            self.assertIsNotNone(reason, role)
        self.assertIsNone(self.training.unseen_reason(q(
            "Q1", family_id="F1", partition_roles=["reserved"])))
        # Reserved in one family but teaching in another: refused.
        self.assertIsNotNone(self.training.unseen_reason(q(
            "Q1", family_id="F1",
            partition_roles=["reserved", "teaching"],
            partition_families=["F1", "F1"])))

    def test_multi_family_excluded_until_resolved(self):
        reason = self.training.unseen_reason(q(
            "Q1", partition_roles=["reserved", "reserved"],
            partition_families=["F1", "F2"]))
        self.assertEqual(reason, "multi_family")

    def test_registry_v1_parse_and_roles(self):
        root = Path(self.tmp.name)
        (root / "knowledge").mkdir()
        (root / "knowledge/family-partition.json").write_text(json.dumps({
            "meta": {"format": "family-partition-registry-v1"},
            "counts": {"unseen_pool_valid_reserved": 1},
            "entries": [
                {"family": "da-rate", "subfamily": "annual",
                 "question_id": "Q-RES", "partition": "reserved",
                 "eligibility": None},
                {"family": "da-rate", "subfamily": "annual",
                 "question_id": "Q-TEACH", "partition": "teaching"},
                {"family": "fam-a", "question_id": "Q-MULTI",
                 "partition": "reserved"},
                {"family": "fam-b", "question_id": "Q-MULTI",
                 "partition": "reserved"},
            ]}), encoding="utf-8")
        repo = Repository(root, root / "index.sqlite3")
        res = repo.with_family(q("Q-RES"))
        self.assertEqual(res["family_id"], "da-rate::annual")
        self.assertEqual(res["partition_roles"], ["reserved"])
        self.assertIsNone(self.training.unseen_reason(res))
        teach = repo.with_family(q("Q-TEACH"))
        self.assertEqual(self.training.unseen_reason(teach),
                         "partition_role_teaching")
        multi = repo.with_family(q("Q-MULTI"))
        self.assertNotIn("family_id", multi)
        self.assertEqual(self.training.unseen_reason(multi), "multi_family")
        self.assertIsNone(repo.family_id_for("Q-MULTI"))


class DrillLockTests(unittest.TestCase):
    def test_locked_slot_not_shown_scored_or_skipped(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        training = TrainingService(Path(tmp.name) / "user.sqlite3")
        locked = {"Q-LOCK"}

        class Repo:
            root_id = "root-a"

            def revision(self):
                return 1

            def get(self, kind, identifier, drafts=False):
                return {"id": identifier, "revision": 1,
                        "stem": "s", "options": []}

        drills = DrillService(training, Repo(),
                              can_practice=lambda qid: qid not in locked)
        state = drills._store("node", "N1", "t", "quantitative", [
            {"question_id": "Q-LOCK", "question_revision": 1,
             "occurrence_id": None, "source_number": "1",
             "gradable": 1, "skip_reason": None},
            {"question_id": "Q-FREE", "question_revision": 1,
             "occurrence_id": None, "source_number": "2",
             "gradable": 1, "skip_reason": None}])
        items = {i["question_id"]: i for i in state["items"]}
        self.assertEqual(items["Q-LOCK"]["gradable"], 0)
        self.assertEqual(items["Q-FREE"]["gradable"], 1)
        # Pre-existing set, exam starts afterwards.
        locked.clear()
        state2 = drills._store("node", "N1", "t", "quantitative", [
            {"question_id": "Q-LOCK", "question_revision": 1,
             "occurrence_id": None, "source_number": "1",
             "gradable": 1, "skip_reason": None}])
        locked.add("Q-LOCK")
        current = drills.current(state2["id"])
        self.assertIsNone(current["question"])
        self.assertTrue(current["locked"])
        with self.assertRaises(ValueError):
            drills.skip(state2["id"], 1)
        with training._connection() as conn:
            exposures = conn.execute(
                "SELECT COUNT(*) FROM question_exposures").fetchone()[0]
        self.assertEqual(exposures, 0)
        locked.clear()
        self.assertIsNotNone(drills.current(state2["id"])["question"])


class ExposureEntryTests(unittest.TestCase):
    def test_review_detail_records_answer_exposure(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        training = TrainingService(Path(tmp.name) / "user.sqlite3")
        question = {"id": "Q1", "revision": 1, "status": "published",
                    "module": "quantitative", "stem": "s", "options": [],
                    "answer": "A", "answer_status": "provided",
                    "question_type": "single_choice"}
        with training._connection() as conn:
            conn.execute("INSERT INTO attempts(id,question_id,revision,snapshot,"
                         "answer,correct,submitted_at) VALUES ('a1','Q1',1,?,"
                         "'\"A\"',1,CURRENT_TIMESTAMP)",
                         (json.dumps(question),))
            conn.execute("INSERT INTO review(attempt_id,due,reason) "
                         "VALUES ('a1','2026-01-01','x')")
        self.assertIsNotNone(training.review_detail("a1"))
        with training._connection() as conn:
            rows = [dict(r) for r in conn.execute(
                "SELECT entry_point,shown_scope FROM question_exposures")]
        self.assertEqual(rows, [{"entry_point": "review",
                                 "shown_scope": "answer"}])


if __name__ == "__main__":
    unittest.main()


class MultiSolutionIdentityTests(unittest.TestCase):
    """Same strategy, two solutions: identity survives selection,
    change, and restart review; bare strategy stays unknown."""

    def test_identity_and_ambiguous_bare_strategy(self):
        from tests.data.test_d1_fixture import analysis, strategy_link
        from tests.data.test_selection_session import (
            CHOICE, SelectionSessionTests, write_jsonl)
        case = SelectionSessionTests("test_method_right_calculation_wrong")
        SelectionSessionTests.setUpClass()
        try:
            case.setUp()
            analyses = case.root / "questions/analyses/step4.jsonl"
            write_jsonl(analyses, [
                analysis("ANA-S4-A", "SOL-A", "standard", question_id=CHOICE),
                analysis("ANA-S4-B", "SOL-B", "shortcut", question_id=CHOICE)])
            extra = case.root / "questions/strategy_links/step4.jsonl"
            write_jsonl(extra, [
                strategy_link("QSL-S-7", CHOICE, strategy_id="STR-A",
                              solution_key="SOL-A", revision=3),
                strategy_link("QSL-S-8", CHOICE, strategy_id="STR-A",
                              solution_key="SOL-B", role="alternative",
                              revision=5)])
            try:
                self.assertEqual(case.repo.refresh().errors, ())
                # Bare strategy naming several links: unknown, unbound.
                sid, _ = case.start()
                sel = case.service.submit_selection(sid, "STR-A", drafts=True)
                self.assertEqual(sel["selection_status"], "unverified")
                self.assertIsNone(case.service.review(sid)["initial_link_id"])
                # Exact second solution, then change to first.
                sid, rec = case.start()
                options = {o["link_id"]: o for o in rec["first_step_options"]}
                self.assertEqual(options["QSL-S-8"]["solution_key"], "SOL-B")
                self.assertIn("SOL-B", options["QSL-S-8"]["first_step"])
                case.service.submit_selection(sid, "QSL-S-8", drafts=True)
                case.service.begin_solve(sid, drafts=True)
                changed = case.service.set_actual_method(
                    sid, "QSL-S-7", drafts=True, reason="换解法")
                self.assertEqual(
                    (changed["initial_solution_key"],
                     changed["actual_solution_key"]), ("SOL-B", "SOL-A"))
                review = case.service.review(sid)
                self.assertEqual(
                    (review["initial_link_id"], review["initial_solution_key"],
                     review["initial_link_revision"]),
                    ("QSL-S-8", "SOL-B", 5))
                self.assertEqual(
                    (review["actual_link_id"], review["actual_solution_key"],
                     review["actual_link_revision"]),
                    ("QSL-S-7", "SOL-A", 3))
                event = review["change_events"][-1]
                self.assertEqual(
                    (event["from_link_id"], event["from_solution_key"],
                     event["to_link_id"], event["to_solution_key"]),
                    ("QSL-S-8", "SOL-B", "QSL-S-7", "SOL-A"))
                context = case.training.attempt_context(review["attempt_id"])
                self.assertEqual(
                    (context["link_id"], context["solution_key"],
                     context["link_revision"]), ("QSL-S-7", "SOL-A", 3))
            finally:
                extra.unlink()
                analyses.unlink()
                case.repo.refresh()
        finally:
            SelectionSessionTests.tearDownClass()
