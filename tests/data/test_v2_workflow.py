"""Verify compatibility, snapshot isolation, and the native learning services."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.catalog import markdown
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

    def test_index_reparses_only_changed_notes_and_checks_full_refresh(self):
        node = self.repo.get("node", "QR-ENG-01-001", drafts=True)
        path = self.root / node["path"]
        content = path.read_text(encoding="utf-8")
        old = "典型例题"
        new = "新例题述"
        self.assertIn(old, content)
        # Keep the required heading and make a same-length edit in the body.
        content += "\n" + old
        path.write_text(content, encoding="utf-8")
        self.assertTrue(self.repo.refresh().updated)
        before = path.stat()
        path.write_text(content[:-len(old)] + new, encoding="utf-8")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        with patch('scripts.validation.markdown', wraps=markdown) as parse:
            self.assertTrue(self.repo.refresh().updated)
            self.assertEqual(parse.call_count, 1)
            self.assertIn(new, self.repo.get("node", node["meta"]["id"], drafts=True)["body"])
            parse.reset_mock()
            self.assertTrue(self.repo.refresh(full=True).updated)
            self.assertGreater(parse.call_count, 1)

    def test_timed_exam_uses_saved_section_deadlines_on_resume(self):
        exams = ExamService(self.training, self.repo)
        paper_id = "PAPER-ORIGINAL-000001"
        paper = self.repo.get("paper", paper_id, drafts=True)
        profile = self.repo.get("profile", paper["profile_id"], drafts=True)
        for section in profile["sections"]:
            section["duration_seconds"] = 60

        def get(kind, identifier, **kwargs):
            return profile if kind == "profile" else original_get(kind, identifier, **kwargs)

        original_get = self.repo.get
        with patch.object(self.repo, 'get', side_effect=get), patch('xc.exams.time.time', return_value=1000):
            session = exams.start(paper_id, drafts=True)
            state = exams.state(session)
            self.assertEqual((state['active_module'], state['section_remaining']), ('political_theory', 60))
            questions = {q['module']: q['id'] for q in state['questions']}
            first = questions['political_theory']
            second = questions['general_knowledge']
            self.assertTrue(exams.save(session, first, 'A'))
            self.assertFalse(exams.save(session, second, 'A'))
        resumed = ExamService(self.training, self.repo)
        with patch('xc.exams.time.time', return_value=1060):
            state = resumed.state(session)
            self.assertEqual(state['active_module'], 'general_knowledge')
            self.assertEqual(state['answers'], {first: 'A'})
            self.assertIsNone(state['results'])
            self.assertFalse(resumed.save(session, first, 'B'))
            self.assertFalse(resumed.set_mark(session, first, True))
            self.assertTrue(resumed.save(session, second, 'A'))
        with patch('xc.exams.time.time', return_value=1360):
            state = resumed.state(session)
            self.assertTrue(state['submitted'])
            self.assertIsNone(state['active_module'])
            self.assertEqual(state['answers'], {first: 'A', second: 'A'})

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
        self.assertIsNone(self.training.review_detail(first))
        self.assertIsNone(self.training.review_detail(retry, drafts=True))
        original, answer, revision = self.training.review_detail(first, drafts=True)
        self.assertEqual((original["id"], answer, revision), (item["id"], "9", item["revision"]))
        self.assertEqual(original["solutions"], item["solutions"])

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

    def test_exam_marks_survive_restart_and_cannot_change_after_submit(self):
        exam = ExamService(self.training, self.repo)
        session = exam.start("PAPER-ORIGINAL-000001", drafts=True)
        questions = exam.state(session)["questions"]
        qid = questions[0]["id"]
        self.assertTrue(exam.set_mark(session, qid, True))
        with self.assertRaises(ValueError):
            exam.set_mark(session, "NOT-IN-EXAM", True)
        reopened = ExamService(self.training, self.repo)
        self.assertEqual(reopened.state(session)["marks"], [qid])
        self.assertTrue(reopened.set_mark(session, qid, False))
        self.assertEqual(reopened.state(session)["marks"], [])
        self.assertTrue(reopened.set_mark(session, qid, True))
        reopened.state(session, submit=True)
        self.assertFalse(reopened.set_mark(session, qid, False))
        self.assertEqual(reopened.state(session)["marks"], [qid])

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
