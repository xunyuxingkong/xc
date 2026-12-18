import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from random import Random

from scripts.catalog import ROOT
from xc.learning.recognition import RecognitionService, candidate_nodes
from xc.repository import Repository
from xc.training import TrainingService


class RecognitionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        self.repo = Repository(self.root, self.root / "index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(self.root / "data/user.sqlite3")
        self.service = RecognitionService(self.repo, self.training, lambda _: True, rng=Random(11))

    def test_prompt_and_abandon_do_not_write_events_or_expose_answers(self):
        self.assertIsNone(self.service.next_prompt("quantitative", drafts=False))
        # 无候选节点的模块不出辨型题；用不存在的模块固定这一分支，
        # 不依赖某个真实模块的节点数量（知识库会持续增长）。
        self.assertIsNone(self.service.next_prompt("__no_such_module__", drafts=True))
        view = self.service.next_prompt("quantitative", drafts=True)
        self.assertEqual(set(view), {"body", "assets", "candidates", "draft", "preview", "mode", "timed", "limit_s"})
        question = self.service.pending[0]
        self.assertNotIn(question["solutions"][0]["content"], view["body"])
        self.assertGreaterEqual(len(view["candidates"]), 2)
        self.service.discard()
        with self.training._connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)

    def test_explicit_wrong_judgment_and_correct_solution_are_separate(self):
        self.service.next_prompt("quantitative", drafts=True)
        question, candidates, _ = self.service.pending
        choice = next(i for i, (key, _) in enumerate(candidates) if key != question["primary_node_id"])
        with self.assertRaisesRegex(ValueError, "先提交"):
            self.training.start(question, recognition="not-a-submitted-event")
        result = self.service.submit(choice, "我的依据", module="quantitative", drafts=True)
        self.assertFalse(result["correct"])
        self.assertEqual(result["verification"], "draft_original")
        self.assertEqual(result["rationale"], "我的依据")
        self.assertIsNone(result["attempt_id"])
        self.assertIsNone(self.service.result(result["id"], drafts=False))
        reopened = RecognitionService(self.repo, TrainingService(self.training.database), lambda _: True)
        self.assertEqual(reopened.latest_unfinished("quantitative", drafts=True)["id"], result["id"])
        attempt = self.training.start(question, recognition=result["id"])
        self.assertEqual(self.training.start(question, recognition=result["id"]), attempt)
        self.assertNotEqual(self.training.start(question), attempt)
        if question["question_type"] == "calculation":
            answer = question["grading"]["answers"][0] if question.get("grading") else next(
                option["text"] for option in question["options"] if option["key"] in question["correct_answer"])
        else:
            answer = (question["correct_answer"] if question["question_type"] == "multiple_choice"
                      else question["correct_answer"][0])
        self.training.save_answer(attempt, answer, 100)
        self.assertTrue(self.training.submit(attempt)["correct"])
        result = reopened.result(result["id"], drafts=True)
        self.assertFalse(result["correct"])
        self.assertTrue(result["answer_correct"])

    def test_active_exam_refuses_judgment_and_preserves_no_event(self):
        self.assertIsNotNone(self.service.next_prompt("quantitative", drafts=True))
        self.service.can_practice = lambda _: False
        with self.assertRaisesRegex(ValueError, "尚未交卷"):
            self.service.submit(0, "", module="quantitative", drafts=True)
        self.assertIsNone(self.service.pending)
        self.assertIsNone(self.service.next_prompt("quantitative", drafts=True))
        self.assertIsNone(self.service.latest_unfinished("quantitative", drafts=True))

    def test_upgrade_backs_up_pre_recognition_database_once(self):
        with self.training._connection() as conn:
            conn.executescript("""DROP TABLE recognition_events;
                               DELETE FROM xc_schema_migrations WHERE component='recognition';
                               CREATE TABLE old_records (value TEXT);
                               INSERT INTO old_records VALUES ('kept');""")
        upgraded = TrainingService(self.training.database)
        backups = upgraded.database.parent / "upgrade-backups"
        backup, = backups.glob("*.sqlite3")
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM old_records").fetchone()[0], "kept")
        with upgraded._connection() as conn:
            self.assertEqual(conn.execute("SELECT version FROM xc_schema_migrations WHERE component='recognition'")
                             .fetchone()[0], 1)
        TrainingService(upgraded.database)
        self.assertEqual(list(backups.glob("*.sqlite3")), [backup])

    def test_related_and_duplicate_titles_are_not_treated_as_wrong_models(self):
        reference = {"id": "MAIN", "title": "主考点", "model_id": "M", "category_id": "C"}
        nodes = {"MAIN": reference,
                 "RELATED": dict(reference, id="RELATED", title="可用替代模型"),
                 "SAME": dict(reference, id="SAME"),
                 "OTHER": dict(reference, id="OTHER", title="另一考点")}
        self.assertEqual({key for key, _ in candidate_nodes(nodes, reference, ["RELATED"], Random(11))},
                         {"MAIN", "OTHER"})
