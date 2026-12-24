"""Recognition pool must never present reserved questions.

Presentation records exposure, so a reserved question drawn by the
recognition page (any mode, preview included) would burn its unseen
eligibility. Directed family/role pools (e.g. 承上启下 teaching)
additionally require unambiguous single-family membership.
"""
import sqlite3
import unittest
from random import Random

from xc.learning.recognition import RecognitionService


def question(qid, roles=None, families=None):
    item = {
        "id": qid, "module": "verbal", "status": "published",
        "stem": f"stem {qid}", "question_type": "single_choice",
        "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}],
        "correct_answer": ["A"], "primary_node_id": "N1",
        "related_node_ids": [], "revision": 1,
        "source": {"type": "exam"},
    }
    if roles is not None:
        item["partition_roles"] = roles
        item["partition_families"] = families or []
    return item


NODES = [{"meta": {"id": f"N{i}", "title": f"考点{i}", "module": "verbal",
                   "model_id": "M", "category_id": "C", "status": "published"}}
         for i in range(1, 6)]


class FakeRepo:
    root_id = "test-root"

    def __init__(self, questions):
        self.questions = questions

    def search(self, kind, module=None, drafts=False, limit=-1, matches=None):
        if kind == "node":
            return list(NODES)
        items = [q for q in self.questions if q["module"] == module]
        return [q for q in items if matches is None or matches(q)]

    def get(self, kind, identifier, drafts=False):
        if kind == "node":
            return next((n for n in NODES if n["meta"]["id"] == identifier), None)
        found = next((q for q in self.questions if q["id"] == identifier), None)
        if found is None:
            return None
        # Real repository.get returns the stored record without the
        # partition enrichment that with_family attaches at draw time.
        return {k: v for k, v in found.items()
                if not k.startswith("partition_")}

    def with_family(self, item):
        # Like the real repository: registry enrichment re-attached
        # from the stored record regardless of the input copy.
        stored = next((q for q in self.questions if q["id"] == item["id"]),
                      item)
        enriched = dict(item)
        for key in ("partition_roles", "partition_families"):
            if key in stored:
                enriched[key] = stored[key]
        return enriched


class FakeTraining:
    def __init__(self):
        self.exposures = []
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            "CREATE TABLE recognition_events(id TEXT, question_id TEXT,"
            " question_revision INT, module TEXT, candidate_nodes TEXT,"
            " selected_node_id TEXT, reference_node_id TEXT,"
            " reference_title TEXT, verification TEXT, source_status TEXT,"
            " rationale TEXT, correct INT, elapsed_ms INT, active_ms INT,"
            " paused_ms INT, unavailable_ms INT, attempt_id TEXT)")
        self.conn.execute(
            "CREATE TABLE attempts(id TEXT, submitted_at TEXT, correct INT)")

    def record_exposure(self, question_id, **kwargs):
        self.exposures.append(question_id)

    def record_result_exposure(self, question_id, **kwargs):
        pass

    def _connection(self):
        return _ConnCtx(self.conn)


class _ConnCtx:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self.conn

    def __exit__(self, *exc):
        self.conn.commit()
        return False


def service(questions):
    training = FakeTraining()
    return RecognitionService(FakeRepo(questions), training,
                              lambda _: True, rng=Random(7)), training


class ReservedPoolTests(unittest.TestCase):
    def test_reserved_never_drawn_in_any_mode(self):
        questions = [question("Q-RES", ["reserved"], ["承上启下"]),
                     question("Q-TEACH", ["teaching"], ["承上启下"])]
        svc, training = service(questions)
        for preview in (False, True):
            for _ in range(5):
                view = svc.next_prompt("verbal", drafts=True, preview=preview)
                self.assertIsNotNone(view)
                self.assertEqual(svc.pending[0]["id"], "Q-TEACH")
                svc.discard()
        self.assertNotIn("Q-RES", training.exposures)

    def test_only_reserved_pool_is_empty_not_fallback(self):
        svc, training = service([question("Q-RES", ["reserved"], ["承上启下"])])
        self.assertIsNone(svc.next_prompt("verbal", drafts=True))
        self.assertIsNone(svc.next_prompt("verbal", drafts=True, preview=True))
        self.assertEqual(training.exposures, [])

    def test_teaching_pool_only_teaching_of_family(self):
        questions = [
            question("Q-T1", ["teaching"], ["承上启下"]),
            question("Q-T2", ["teaching"], ["承上启下"]),
            question("Q-TR", ["training"], ["承上启下"]),
            question("Q-CE", ["counterexample"], ["承上启下"]),
            question("Q-RES", ["reserved"], ["承上启下"]),
            question("Q-OTHER", ["teaching"], ["工程合作"]),
            question("Q-MULTI", ["teaching", "teaching"], ["承上启下", "工程合作"]),
            question("Q-MIXED", ["teaching", "reserved"], ["承上启下"]),
            question("Q-UNKNOWN"),
        ]
        svc, training = service(questions)
        drawn = set()
        for _ in range(2):
            view = svc.next_prompt("verbal", drafts=True,
                                   family="承上启下", role="teaching")
            self.assertIsNotNone(view)
            drawn.add(svc.pending[0]["id"])
            svc.discard()
        self.assertEqual(drawn, {"Q-T1", "Q-T2"})
        # Directed pool exhausted: no repeat cycling within session.
        self.assertIsNone(svc.next_prompt("verbal", drafts=True,
                                          family="承上启下", role="teaching"))
        self.assertTrue(set(training.exposures) <= {"Q-T1", "Q-T2"})

    def test_teaching_pool_three_submit_sequentially(self):
        # Regression: pending question is partition-enriched while
        # repo.get is not; submit must not bounce with 范围已变化,
        # and the 3 teaching questions advance without repeats.
        questions = [question(f"Q-T{i}", ["teaching"], ["承上启下"])
                     for i in (1, 2, 3)]
        questions.append(question("Q-RES", ["reserved"], ["承上启下"]))
        svc, training = service(questions)
        done = []
        for _ in range(3):
            view = svc.next_prompt("verbal", drafts=True,
                                   family="承上启下", role="teaching")
            self.assertIsNotNone(view)
            done.append(svc.pending[0]["id"])
            choice = [cid for cid, _ in svc.pending[1]].index("N1")
            result = svc.submit(choice, "信号", module="verbal", drafts=True)
            self.assertEqual(result["outcome"], "submitted")
            self.assertEqual(result["correct"], 1)
        self.assertEqual(sorted(done), ["Q-T1", "Q-T2", "Q-T3"])
        self.assertIsNone(svc.next_prompt("verbal", drafts=True,
                                          family="承上启下", role="teaching"))
        self.assertNotIn("Q-RES", training.exposures)
        count = training.conn.execute(
            "SELECT COUNT(*) FROM recognition_events").fetchone()[0]
        self.assertEqual(count, 3)

    def test_pool_options_exclude_reserved_and_ambiguous(self):
        questions = [
            question("Q-T1", ["teaching"], ["承上启下"]),
            question("Q-T2", ["teaching"], ["承上启下"]),
            question("Q-RES", ["reserved"], ["承上启下"]),
            question("Q-MULTI", ["teaching", "training"], ["承上启下", "工程合作"]),
            question("Q-UNKNOWN"),
        ]
        svc, _ = service(questions)
        self.assertEqual(svc.pool_options("verbal", drafts=True),
                         (("承上启下", "teaching", 2),))

    def test_preview_gaps_hide_reserved_faces(self):
        bad = question("Q-RES-BAD", ["reserved"], ["承上启下"])
        bad["classification_status"] = "unclassified"
        bad["primary_node_id"] = None
        svc, _ = service([bad])
        self.assertEqual(svc.preview_gaps("verbal", drafts=True), [])


if __name__ == "__main__":
    unittest.main()
