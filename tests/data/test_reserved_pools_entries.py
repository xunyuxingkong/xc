"""Reserved questions must never be presented outside 未见复测.

同法练习 / 独立选法 / 短练 share the recognition fail-closed gate and
directed family/role pools (承上启下 training/counterexample) that
never repeat within a session and never fall back. System-assembled
drills (node/strategy), custom exam assembly and model-card
demonstrations exclude reserved too. A formal whole-paper exam (and
whole-paper drill) is the user's explicit paper choice and exempt.
"""
import tempfile
import unittest
from pathlib import Path
from random import Random

from xc.drills import DrillService
from xc.exams import ExamService
from xc.learning.method_practice import (IndependentSelectionService,
                                         MethodPracticeService)
from xc.learning.model_card import model_card
from xc.training import TrainingService

MODULE = "verbal_reasoning"
FAMILY = "承上启下"
STRATEGY = {"id": "STR-1", "title": "承上启下套路", "module": MODULE,
            "status": "published", "steps": ["找衔接信号"],
            "conditions": ["上下文衔接"], "exclusions": [],
            "method_ids": [], "node_ids": ["N1"]}
NODES = [{"meta": {"id": f"N{i}", "title": f"考点{i}", "module": MODULE,
                   "model_id": "M", "category_id": "C",
                   "status": "published", "learning": {},
                   "question_ids": []}} for i in range(1, 6)]


def question(qid, role):
    return {"id": qid, "module": MODULE, "status": "published",
            "stem": f"stem {qid}", "question_type": "single_choice",
            "options": [{"key": "A", "text": "a"}, {"key": "B", "text": "b"}],
            "correct_answer": ["A"], "primary_node_id": "N1",
            "related_node_ids": [], "revision": 1, "difficulty": 3,
            "source": {"type": "exam"}, "assets": [], "group_id": None,
            "partition_roles": [role], "partition_families": [FAMILY]}


QUESTIONS = [question("Q-TR1", "training"), question("Q-TR2", "training"),
             question("Q-CE1", "counterexample"),
             question("Q-RES", "reserved")]


def link(qid):
    return {"id": f"L-{qid}", "strategy_id": "STR-1", "question_id": qid,
            "role": "preferred", "verification": "verified",
            "applicability": "applicable", "question_revision": 1,
            "matched_conditions": ["上下文衔接"]}


class FakeRepo:
    root_id = "test-root"

    def __init__(self, questions=QUESTIONS):
        self.questions = list(questions)

    def revision(self):
        return "rev-1"

    def search(self, kind, module=None, drafts=False, limit=-1, matches=None):
        if kind == "node":
            return list(NODES)
        if kind == "strategy":
            return [STRATEGY] if module in (None, MODULE) else []
        items = [q for q in self.questions
                 if module is None or q["module"] == module]
        return [q for q in items if matches is None or matches(q)]

    def get(self, kind, identifier, drafts=False):
        if kind == "node":
            return next((n for n in NODES if n["meta"]["id"] == identifier),
                        None)
        if kind == "strategy":
            return STRATEGY if identifier == "STR-1" else None
        found = next((q for q in self.questions if q["id"] == identifier),
                     None)
        if found is None:
            return None
        return {k: v for k, v in found.items()
                if not k.startswith("partition_")}

    def with_family(self, item):
        stored = next((q for q in self.questions if q["id"] == item["id"]),
                      item)
        enriched = dict(item)
        for key in ("partition_roles", "partition_families"):
            if key in stored:
                enriched[key] = stored[key]
        families = enriched.get("partition_families") or []
        if len(set(families)) == 1:
            enriched["family_id"] = families[0]
        return enriched

    def strategy_questions(self, strategy_id, drafts=False):
        return [{"link": link(q["id"]), "question": self.get("question", q["id"])}
                for q in self.questions]

    def question_strategies(self, question_id, drafts=False):
        return [{"link": link(question_id), "strategy": STRATEGY}]

    def links(self, node_id, drafts=False):
        return ([], [])

    def asset_path(self, identifier):
        return None


class ReservedEntryTests(unittest.TestCase):
    def setUp(self):
        self._folder = tempfile.TemporaryDirectory()
        self.training = TrainingService(
            Path(self._folder.name) / "user.sqlite3")
        self.repo = FakeRepo()

    def tearDown(self):
        self._folder.cleanup()

    def exposures(self):
        with self.training._connection() as conn:
            return [row[0] for row in conn.execute(
                "SELECT question_id FROM question_exposures")]

    def test_same_method_directed_pool_no_reserved_no_repeat(self):
        svc = MethodPracticeService(self.repo, self.training,
                                    lambda _: True, rng=Random(3))
        listed = svc.strategies(MODULE, drafts=True,
                                family=FAMILY, role="training")
        self.assertEqual(listed[0]["question_count"], 2)
        drawn = []
        for _ in range(2):
            view = svc.next_question("STR-1", drafts=True,
                                     family=FAMILY, role="training")
            self.assertIsNotNone(view)
            drawn.append(svc.pending["question"]["id"])
        self.assertEqual(sorted(drawn), ["Q-TR1", "Q-TR2"])
        self.assertIsNone(svc.next_question("STR-1", drafts=True,
                                            family=FAMILY, role="training"))
        # Undirected pool also never draws reserved.
        for _ in range(8):
            svc.next_question("STR-1", drafts=True)
            self.assertNotEqual(svc.pending["question"]["id"], "Q-RES")
        self.assertEqual(svc.solutions("Q-RES", drafts=True), [])

    def test_independent_selection_directed_and_unseen_only_reserved(self):
        svc = IndependentSelectionService(self.repo, self.training,
                                          lambda _: True, rng=Random(5))
        self.assertIn((FAMILY, "training", 2),
                      svc.pool_options(MODULE, drafts=True))
        self.assertNotIn("reserved",
                         [role for _, role, _ in
                          svc.pool_options(MODULE, drafts=True)])
        drawn = []
        for _ in range(2):
            view = svc.next_session(MODULE, drafts=True,
                                    family=FAMILY, role="training")
            self.assertIsNotNone(view)
            drawn.append(view["question_id"])
        self.assertEqual(sorted(drawn), ["Q-TR1", "Q-TR2"])
        self.assertIsNone(svc.next_session(MODULE, drafts=True,
                                           family=FAMILY, role="training"))
        with self.assertRaises(ValueError):
            svc.start("Q-RES", drafts=True)
        # 未见复测 is the only entry allowed to present reserved.
        view = svc.start("Q-RES", drafts=True, unseen=True)
        self.assertEqual(view["question_id"], "Q-RES")

    def test_short_directed_pool_no_reserved_no_repeat(self):
        svc = IndependentSelectionService(self.repo, self.training,
                                          lambda _: True, rng=Random(9))
        drawn = []
        for _ in range(2):
            view = svc.next_short(MODULE, "first_step", drafts=True,
                                  family=FAMILY, role="training")
            self.assertIsNotNone(view)
            drawn.append(view["question_id"])
        self.assertEqual(sorted(drawn), ["Q-TR1", "Q-TR2"])
        self.assertIsNone(svc.next_short(MODULE, "first_step", drafts=True,
                                         family=FAMILY, role="training"))
        with self.assertRaises(ValueError):
            svc.start_short("Q-RES", "first_step", drafts=True)

    def test_node_and_strategy_drills_exclude_reserved(self):
        drills = DrillService(self.training, self.repo, lambda _: True)
        node = dict(NODES[0]["meta"], question_ids=[])
        self.repo.get = lambda kind, identifier, drafts=False: (
            {"meta": node} if kind == "node" else
            STRATEGY if kind == "strategy" else
            FakeRepo.get(self.repo, kind, identifier, drafts=drafts))
        for created in (drills.create_from_node("N1", drafts=True),
                        drills.create_from_strategy("STR-1", drafts=True)):
            ids = [item["question_id"] for item in created["items"]]
            self.assertNotIn("Q-RES", ids)
            self.assertEqual(sorted(ids), ["Q-CE1", "Q-TR1", "Q-TR2"])

    def test_custom_exam_pool_excludes_reserved(self):
        exams = ExamService(self.training, self.repo)
        session = exams.start_custom(MODULE, 3, 3600, drafts=True)
        with self.training._connection() as conn:
            snapshot = conn.execute(
                "SELECT snapshot FROM exams WHERE id=?",
                (session,)).fetchone()[0]
        self.assertNotIn("Q-RES", snapshot)
        with self.assertRaises(ValueError):
            exams.start_custom(MODULE, 4, 3600, drafts=True)

    def test_model_card_demonstration_excludes_reserved(self):
        node = dict(NODES[0]["meta"],
                    question_ids=["Q-TR1", "Q-RES"])
        repo = FakeRepo()
        original_get = repo.get
        repo.get = lambda kind, identifier, drafts=False: (
            {"meta": node} if kind == "node" else
            original_get(kind, identifier, drafts=drafts))
        card = model_card(repo, "N1", drafts=True,
                          can_practice=lambda _: True,
                          training=self.training)
        self.assertEqual([q["id"] for q in card["questions"]], ["Q-TR1"])
        self.assertNotIn("Q-RES", [q["id"] for q in card["examples"]])
        self.assertNotIn("Q-RES", self.exposures())


if __name__ == "__main__":
    unittest.main()
