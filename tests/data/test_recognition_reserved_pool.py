"""Recognition pool must never present reserved questions.

Presentation records exposure, so a reserved question drawn by the
recognition page (any mode, preview included) would burn its unseen
eligibility. Directed family/role pools (e.g. 承上启下 teaching)
additionally require unambiguous single-family membership.
"""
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
        return next((q for q in self.questions if q["id"] == identifier), None)

    def with_family(self, item):
        return item


class FakeTraining:
    def __init__(self):
        self.exposures = []

    def record_exposure(self, question_id, **kwargs):
        self.exposures.append(question_id)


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
        for _ in range(6):
            view = svc.next_prompt("verbal", drafts=True,
                                   family="承上启下", role="teaching")
            self.assertIsNotNone(view)
            drawn.add(svc.pending[0]["id"])
            svc.discard()
        self.assertEqual(drawn, {"Q-T1", "Q-T2"})
        self.assertTrue(set(training.exposures) <= {"Q-T1", "Q-T2"})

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
