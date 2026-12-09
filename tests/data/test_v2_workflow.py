"""Verify compatibility, snapshot isolation, and the native learning services."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.validation import ValidationService
from xc.exams import ExamService
from xc.proposals import ProposalService
from xc.repository import Repository
from xc.training import TrainingService

ROOT = Path(__file__).resolve().parents[2]


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        self.repo = Repository(self.root, self.root / "index.sqlite3")
        status = self.repo.refresh()
        self.assertEqual(status.errors, ())
        self.training = TrainingService(self.root / "user.sqlite3")

    def test_bad_external_edit_keeps_last_snapshot(self):
        original = self.repo.search("node", "语境", "verbal_reasoning", drafts=True)
        self.assertTrue(original)
        self.assertFalse(self.repo.search("node", "语境", "verbal_reasoning"))
        path = self.root / original[0]["path"]
        text = path.read_text(encoding="utf-8")
        path.write_text("invalid yaml\n", encoding="utf-8")
        result = self.repo.refresh()
        self.assertTrue(result.errors)
        retained = self.repo.search("node", "语境", "verbal_reasoning", drafts=True)
        self.assertEqual(retained[0]["meta"]["id"], original[0]["meta"]["id"])
        path.write_text(text + "\n独立外部更改标记。\n", encoding="utf-8")
        renamed = path.parent / "moved" / path.name
        renamed.parent.mkdir()
        path.rename(renamed)
        self.assertTrue(self.repo.refresh().updated)
        self.assertEqual(self.repo.obsidian_path(original[0]["meta"]["id"], drafts=True), renamed)
        self.assertEqual(len(self.repo.search("node", "外部更改标记", drafts=True)), 1)

    def test_attempts_resume_and_retry_preserve_prior_result(self):
        item = self.repo.get("question", "Q-ORIGINAL-NA-000001", drafts=True)
        first = self.training.start(item)
        self.assertNotIn("correct_answer", self.training.resume(first)["question"])
        self.training.save_answer(first, "9", 6000)
        self.assertFalse(self.training.submit(first)["correct"])
        self.assertEqual(self.training.start(item), first)
        retry = self.training.start(item, retry=True)
        self.training.save_answer(retry, "12/2", 4000)
        self.assertTrue(self.training.submit(retry)["correct"])
        self.assertFalse(self.training.submit(first)["correct"])
        stats = self.training.statistics(drafts=True)["quantitative"]
        self.assertEqual((stats["first"], stats["first_correct"], stats["repeat_correct"]), (1, 0, 1))
        self.assertEqual(self.training.statistics(), {})
        self.training.set_reason(first, "数量单位")
        self.training.review(first, True)
        self.assertEqual(self.training.review_items(drafts=True)[0]["reason"], "数量单位")

    def test_mock_exam_hides_answers_and_freezes_material(self):
        exam = ExamService(self.training, self.repo)
        session = exam.start("PAPER-ORIGINAL-000001", drafts=True)
        state = exam.state(session)
        self.assertIsNone(state["results"])
        self.assertEqual(len(state["questions"]), 6)
        item = state["questions"][-1]
        self.assertTrue(item["materials"])
        self.assertNotIn("solutions", item)
        self.assertTrue(exam.save(session, item["id"], "A"))
        self.assertTrue(exam.state(session, submit=True)["results"][item["id"]]["correct"])
        self.assertFalse(exam.save(session, item["id"], "B"))
        self.assertTrue(exam.state(session)["results"][item["id"]]["correct"])

    def test_proposal_conflict_and_path_rejected(self):
        service = ProposalService(self.root, self.root / "queue")
        with self.assertRaises(ValueError):
            service.stage("bad", {"../bad.md": "bad"})
        node = self.repo.search("node", "语境", drafts=True)[0]
        path = self.root / node["path"]
        original = path.read_text(encoding="utf-8")
        identifier = service.stage("补充示例", {node["path"]: original + "\n提案内容。\n"})
        self.assertNotIn("提案内容", path.read_text(encoding="utf-8"))
        path.write_text(original + "\n用户另行编辑。\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "源文件已更新"):
            service.approve(identifier)
        self.assertIn("用户另行编辑", path.read_text(encoding="utf-8"))

    def test_invalid_group_reference_rejected(self):
        path = self.root / "questions/group/original.jsonl"
        group = json.loads(path.read_text(encoding="utf-8"))
        group["material_ids"] = ["MAT-MISSING-000001"]
        changes = {path.relative_to(self.root).as_posix(): json.dumps(group).encode()}
        result = ValidationService(self.root).validate(changes)
        self.assertTrue(any("材料不存在" in error for error in result.errors), result.errors)


if __name__ == "__main__":
    unittest.main()
