"""答案状态与判分隔离：非 provided 的题可阅读但不可自动计分。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import ROOT
from xc.exams import ExamService
from xc.projections import is_gradable, public_occurrence, public_question
from xc.repository import Repository
from xc.training import TrainingService, grade

DISPUTED = {
    "id": "Q-DISPUTED-000001", "module": "quantitative", "revision": 1,
    "source": {"type": "original", "exam": None, "region": None, "year": None, "paper": None,
               "number": None, "reference": "原创练习", "verified": False},
    "stem": "来源给出两个字母答案的题", "options": [{"key": "A", "text": "甲"}, {"key": "B", "text": "乙"}],
    "correct_answer": [], "question_type": "single_choice",
    "primary_node_id": "QR-CMB-02-001", "related_node_ids": [], "method_ids": [],
    "difficulty": 3, "target_time_seconds": 60, "solutions": [], "pitfalls": [], "assets": [],
    "group_id": None, "material_ids": [], "paper_refs": [], "explanation_status": "draft",
    "source_ref": None, "status": "draft",
    "answer_status": "disputed", "answer_dispute_reason": "来源给出两个字母答案",
}

SETTLED = dict(DISPUTED, id="Q-SETTLED-000001", correct_answer=["A"], answer_status="provided",
               answer_dispute_reason=None)


class AnswerIsolationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.training = TrainingService(self.root / "user.sqlite3")

    def test_is_gradable_defaults_to_provided(self):
        self.assertTrue(is_gradable({"id": "Q-OLD"}))
        self.assertTrue(is_gradable(SETTLED))
        for status in ("unknown", "disputed", "ambiguous"):
            self.assertFalse(is_gradable(dict(SETTLED, answer_status=status)))

    def test_grade_refuses_unsettled_questions(self):
        with self.assertRaises(ValueError):
            grade(DISPUTED, ["A"])
        self.assertTrue(grade(SETTLED, ["A"]))

    def test_practice_refuses_unsettled_questions(self):
        with self.assertRaises(ValueError):
            self.training.start(DISPUTED)
        attempt = self.training.start(SETTLED)
        self.assertTrue(attempt)

    def test_public_question_never_carries_answer_fields(self):
        preview = public_question(DISPUTED)
        for field in ("correct_answer", "solutions", "grading", "pitfalls", "explanation_status",
                      "answer_dispute_reason"):
            self.assertNotIn(field, preview)
        self.assertEqual(preview["answer_status"], "disputed")

    def test_public_question_is_an_allow_list(self):
        """A field added to the schema later must not leak by default."""
        leaky = dict(DISPUTED, future_answer_key=["A"], model_notes="官方答案 A")
        preview = public_question(leaky)
        self.assertNotIn("future_answer_key", preview)
        self.assertNotIn("model_notes", preview)
        self.assertEqual(preview["id"], DISPUTED["id"])
        self.assertEqual(preview["stem"], DISPUTED["stem"])
        self.assertEqual(preview["options"], DISPUTED["options"])

    def test_public_occurrence_never_carries_paper_answer(self):
        slot = public_occurrence({"id": "OCC-1", "slot_key": "S001", "answer_in_paper": ["C"],
                                  "option_key_map": {"A": "A"}})
        self.assertEqual(slot, {"id": "OCC-1", "slot_key": "S001"})


class ExamIsolationTests(unittest.TestCase):
    """真实题库副本上把一个已有节点下的题改成答案争议，验证隔离行为。"""

    NODE = "QR-CMB-02-001"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.disputed = self.mark_disputed()
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        status = self.repo.refresh()
        self.assertEqual(status.errors, ())
        self.training = TrainingService(self.root / "user.sqlite3")
        self.exams = ExamService(self.training, self.repo)

    def mark_disputed(self):
        """把某个知识节点下的全部题目改成答案争议，返回被改的题目 ID。"""
        changed = []
        for path in sorted((self.root / "questions").rglob("*.jsonl")):
            lines = path.read_text(encoding="utf-8").splitlines()
            touched = False
            for index, line in enumerate(lines):
                if not line.strip():
                    continue
                item = json.loads(line)
                if item.get("primary_node_id") != self.NODE or "stem" not in item:
                    continue
                item.update(answer_status="disputed", correct_answer=[],
                            answer_dispute_reason="来源给出两个字母答案")
                item.pop("grading", None)
                lines[index] = json.dumps(item, ensure_ascii=False)
                changed.append(item["id"])
                touched = True
            if touched:
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertTrue(changed)
        return changed

    def test_disputed_question_stays_readable_in_the_index(self):
        question = self.repo.get("question", self.disputed[0], drafts=True)
        self.assertIsNotNone(question)
        self.assertEqual(question["answer_status"], "disputed")
        self.assertEqual(question["correct_answer"], [])

    def test_disputed_question_preview_hides_answer_fields(self):
        preview = public_question(self.repo.get("question", self.disputed[0], drafts=True))
        for field in ("correct_answer", "solutions", "grading", "pitfalls", "explanation_status"):
            self.assertNotIn(field, preview)

    def test_freezing_a_disputed_question_is_refused(self):
        question = self.repo.get("question", self.disputed[0], drafts=True)
        with self.assertRaises(ValueError):
            self.exams._freeze_question(question, True)

    def test_custom_exam_excludes_unsettled_questions(self):
        with self.assertRaises(ValueError) as caught:
            self.exams.start_custom("quantitative", 1, 600, drafts=True, seed=1, node_id=self.NODE)
        self.assertIn("不足", str(caught.exception))

    def test_custom_exam_still_builds_from_settled_questions(self):
        session = self.exams.start_custom("quantitative", 1, 600, drafts=True, seed=1)
        self.assertTrue(session)


if __name__ == "__main__":
    unittest.main()
