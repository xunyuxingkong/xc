"""P0 remaining: exam-lock bypasses, P0-09 root isolation, classify_rows.

- workbench exercises instance must receive the exam-lock callback;
- paper panel must not enable knowledge/drill for a locked slot;
- same-method submit goes through the service lock check;
- a shared index must never serve another root's content (P0-09):
  valid A -> invalid B -> valid B -> invalid B again;
- method_practice / drills use the shared classify_rows verdict, so a
  conflicting preferred+rejected pair is unknown everywhere.
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from scripts.catalog import ROOT
from xc.drills import DrillService
from xc.learning.method_practice import IndependentSelectionService, MethodPracticeService
from xc.repository import Repository
from xc.training import TrainingService
from tests.data.test_d1_contract import strategy, strategy_link


def make_root(base, name, *, broken=False):
    root = Path(base) / name
    for folder in ("schemas", "questions", "knowledge"):
        shutil.copytree(ROOT / folder, root / folder,
                        ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
    strategy_path = root / "knowledge/learning/strategies/STR-D1-ENG-LCM.yaml"
    strategy_path.parent.mkdir(parents=True, exist_ok=True)
    strategy_path.write_text(yaml.safe_dump(strategy(), allow_unicode=True,
                                            sort_keys=False), encoding="utf-8")
    links = [strategy_link(id="QSL-P0-001"),
             strategy_link(id="QSL-P0-002", role="rejected",
                           applicability="inapplicable", matched_conditions=[])]
    path = root / "questions/strategy_links/p0-demo.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n"
                            for item in links), encoding="utf-8")
    if broken:
        break_root(root)
    return root


def break_root(root):
    path = root / "questions/strategy_links/p0-demo.jsonl"
    path.write_text("{not json\n", encoding="utf-8")


def fix_root(root):
    links = [strategy_link(id="QSL-P0-001"),
             strategy_link(id="QSL-P0-002", role="rejected",
                           applicability="inapplicable", matched_conditions=[])]
    path = root / "questions/strategy_links/p0-demo.jsonl"
    path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n"
                            for item in links), encoding="utf-8")


class RootIsolationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = temporary.name
        self.database = Path(self.base) / "data/index.sqlite3"

    def test_valid_a_invalid_b_valid_b_invalid_b(self):
        root_a = make_root(self.base, "a")
        repo_a = Repository(root_a, self.database)
        status = repo_a.refresh()
        self.assertEqual(status.errors, ())
        question_id = strategy_link()["question_id"]
        self.assertIsNotNone(repo_a.get("question", question_id, drafts=True))

        root_b = make_root(self.base, "b", broken=True)
        repo_b = Repository(root_b, self.database)
        status = repo_b.refresh()
        self.assertTrue(status.errors)
        self.assertEqual(status.revision, 0)
        # B must not see A's content through the shared index.
        self.assertIsNone(repo_b.get("question", question_id, drafts=True))
        self.assertEqual(repo_b.search("question", drafts=True, limit=-1), [])
        self.assertEqual(repo_b.revision(), 0)
        self.assertEqual(repo_b.tree(), [])
        self.assertEqual(repo_b.question_strategies(question_id, drafts=True), [])
        # A still sees its own index.
        self.assertIsNotNone(repo_a.get("question", question_id, drafts=True))

        fix_root(root_b)
        status = repo_b.refresh()
        self.assertEqual(status.errors, ())
        self.assertIsNotNone(repo_b.get("question", question_id, drafts=True))

        break_root(root_b)
        status = repo_b.refresh()
        self.assertTrue(status.errors)
        # Same root failure keeps the last valid revision of B.
        self.assertGreater(status.revision, 0)
        self.assertIsNotNone(repo_b.get("question", question_id, drafts=True))


class ClassifyRowsEntryTests(unittest.TestCase):
    """Conflicting pair: unknown in selection, short drills, drills, solutions."""

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = make_root(temporary.name, "root")
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(self.root / "data/user.sqlite3")
        self.question_id = strategy_link()["question_id"]
        self.strategy_id = strategy_link()["strategy_id"]

    def test_solutions_and_drills_exclude_conflicting_pair(self):
        service = MethodPracticeService(self.repo, self.training, lambda _: True)
        self.assertEqual(service.solutions(self.question_id, drafts=True), [])
        drills = DrillService(self.training, self.repo)
        with self.assertRaises(ValueError):
            drills.create_from_strategy(self.strategy_id, drafts=True)

    def test_selection_status_unknown_for_conflicting_pair(self):
        service = IndependentSelectionService(self.repo, self.training, lambda _: True)
        question = self.repo.get("question", self.question_id, drafts=True)
        links = service._links(self.question_id, question.get("revision", 1), drafts=True)
        statuses = service._statuses(links, question)
        self.assertEqual(statuses, ["unverified", "unverified"])

    def test_same_method_submit_rechecks_lock(self):
        locked = {"value": False}
        service = MethodPracticeService(
            self.repo, self.training, lambda _: not locked["value"])
        attempt_id = self.training.start(
            {"id": self.question_id, "revision": 1, "module": "quantitative",
             "answer": "A", "options": [{"key": "A"}, {"key": "B"}]},
            materials=[], strategy={"strategy_id": None, "link_id": None})
        locked["value"] = True
        with self.assertRaises(ValueError):
            service.submit_answer(attempt_id, "A", 100, drafts=True)
        with self.training._connection() as conn:
            row = conn.execute("SELECT submitted_at FROM attempts WHERE id=?",
                               (attempt_id,)).fetchone()
        self.assertIsNone(row["submitted_at"])


class DesktopWiringTests(unittest.TestCase):
    def test_workbench_exercises_get_lock_callback(self):
        source = (ROOT / "xc/desktop.py").read_text(encoding="utf-8")
        exercises = source[source.index("exercises = QuestionBankPanel"):]
        exercises = exercises[:exercises.index("exercises.precheck")]
        self.assertIn("can_reveal=self.practice.can_practice", exercises)

    def test_paper_panel_disables_knowledge_and_drill_when_blocked(self):
        source = (ROOT / "xc/paper_panel.py").read_text(encoding="utf-8")
        self.assertIn("self.knowledge.setEnabled(bool(self.open_knowledge and question\n"
                      "                                       and not blocked", source)
        self.assertIn("self.drill.setEnabled(bool(self.open_drill and not blocked", source)


if __name__ == "__main__":
    unittest.main()
