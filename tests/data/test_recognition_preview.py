"""A5-06: exam-draft recognition preview stays isolated from formal stats."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from random import Random

from scripts.catalog import ROOT
from xc.learning.recognition import RecognitionService, label_status
from xc.repository import Repository
from xc.training import TrainingService


def exam_question(identifier, **overrides):
    question = {
        "schema_version": 2, "revision": 1, "id": identifier,
        "module": "quantitative",
        "source": {"type": "exam", "exam": "fixture", "region": None, "year": 2020,
                   "paper": "fixture", "number": 1, "reference": "自编夹具", "verified": False},
        "source_ref": None, "stem": "夹具题面：两人合作完成同一任务。",
        "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
        "correct_answer": ["A"], "question_type": "single_choice",
        "primary_node_id": "QR-ENG-01-002", "related_node_ids": [], "method_ids": [],
        "difficulty": 1, "target_time_seconds": 30,
        "solutions": [{"type": "standard", "content": "夹具解析"}], "pitfalls": [],
        "assets": [], "group_id": None, "material_ids": [], "paper_refs": [],
        "explanation_status": "draft", "status": "draft",
        "node_links": [{"node_id": "QR-ENG-01-002", "relation": "primary", "status": "draft",
                        "reason": "合作效率可加"}],
    }
    question.update(overrides)
    return question


class RecognitionPreviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        fixtures = [
            exam_question("Q-FIXTURE-EXAM-001"),
            exam_question("Q-FIXTURE-EXAM-002", primary_node_id=None,
                          classification_status="unclassified", node_links=[]),
            exam_question("Q-FIXTURE-EXAM-003", answer_status="disputed", answer_dispute_reason="夹具争议"),
        ]
        path = self.root / "questions" / "fixture-exam.jsonl"
        node = self.root / "knowledge/quantitative/ENG/ENG-01/QR-ENG-01-002.md"
        text = node.read_text(encoding="utf-8")
        node.write_text(text.replace("- Q-ORIGINAL-NA-000002\n",
                                     "- Q-ORIGINAL-NA-000002\n- Q-FIXTURE-EXAM-001\n- Q-FIXTURE-EXAM-003\n"),
                        encoding="utf-8")
        path.write_text("\n".join(json.dumps(item, ensure_ascii=False) for item in fixtures) + "\n",
                        encoding="utf-8")
        self.repo = Repository(self.root, self.root / "index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(self.root / "data/user.sqlite3")
        self.locked = set()
        self.service = RecognitionService(
            self.repo, self.training, lambda qid: qid not in self.locked, rng=Random(7))

    def events(self):
        with self.training._connection() as conn:
            return conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0]

    def test_exam_draft_only_in_explicit_preview_and_never_written(self):
        question = self.repo.get("question", "Q-FIXTURE-EXAM-001", drafts=True)
        self.assertIsNone(label_status(question))
        self.assertEqual(label_status(question, preview=True), "preview_exam_draft")
        # Without preview the exam draft is never drawn.
        for _ in range(5):
            view = self.service.next_prompt("quantitative", drafts=True)
            self.assertFalse(view["preview"])
            self.service.discard()
        # Preview draws it, hides the target before submit, reveals basis after.
        seen_preview = False
        for _ in range(20):
            view = self.service.next_prompt("quantitative", drafts=True, preview=True)
            if view["preview"]:
                seen_preview = True
                self.assertNotIn("合作效率可加", view["body"])
                pending, candidates, _ = self.service.pending
                choice = next(i for i, (key, _) in enumerate(candidates)
                              if key == pending["primary_node_id"])
                result = self.service.submit(choice, "效率可加", module="quantitative",
                                             drafts=True, preview=True)
                self.assertTrue(result["preview"])
                self.assertTrue(result["correct"])
                self.assertEqual(result["basis"], "合作效率可加")
                self.assertFalse(result["can_solve"])
                break
            self.service.discard()
        self.assertTrue(seen_preview)
        self.assertEqual(self.events(), 0)
        self.assertIsNone(self.service.latest_unfinished("quantitative", drafts=True))

    def test_gaps_browsable_not_judged_and_locked_shielded(self):
        gaps = {gap["question_id"]: gap["reasons"]
                for gap in self.service.preview_gaps("quantitative", drafts=True)}
        self.assertIn("unclassified", gaps["Q-FIXTURE-EXAM-002"])
        self.assertIn("answer_disputed", gaps["Q-FIXTURE-EXAM-003"])
        self.assertNotIn("Q-FIXTURE-EXAM-001", gaps)
        self.locked.add("Q-FIXTURE-EXAM-002")
        gaps = {gap["question_id"] for gap in self.service.preview_gaps("quantitative", drafts=True)}
        self.assertNotIn("Q-FIXTURE-EXAM-002", gaps)
        # Locked preview question cannot be submitted either.
        self.locked = {"Q-FIXTURE-EXAM-001"}
        for _ in range(20):
            view = self.service.next_prompt("quantitative", drafts=True, preview=True)
            self.assertFalse(view["preview"])
            self.service.discard()
        self.assertEqual(self.events(), 0)


if __name__ == "__main__":
    unittest.main()
