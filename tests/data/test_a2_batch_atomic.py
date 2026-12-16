"""A2-07 批次中断、失败回滚、索引原子发布与活跃作答快照冻结。"""
import json
from contextlib import closing
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.catalog import ROOT
from scripts.import_batch import FORMAT, prepare
from scripts.migrate_v1_to_v2 import apply
from scripts.validation import ValidationService
from xc.exams import ExamService
from xc.file_transactions import pending, rollback
from xc.repository import Repository
from xc.training import TrainingService

from tests.data.test_d1_import_batch import occurrence, paper, question

BATCH = "K6-TEST-007"


class BatchAtomicTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / "repo"
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.batch = self.base / "batch"
        self.batch.mkdir()

    def seed_batch(self):
        (self.batch / "manifest.json").write_text(json.dumps({
            "format": FORMAT, "batch_id": BATCH,
            "files": {"question": "questions.jsonl", "paper": "papers.jsonl",
                      "occurrence": "occurrences.jsonl"},
            "distribution": "private",
        }, ensure_ascii=False), encoding="utf-8")
        (self.batch / "questions.jsonl").write_text(
            json.dumps(question(), ensure_ascii=False) + "\n", encoding="utf-8")
        (self.batch / "papers.jsonl").write_text(
            json.dumps(paper(), ensure_ascii=False) + "\n", encoding="utf-8")
        (self.batch / "occurrences.jsonl").write_text(
            json.dumps(occurrence(), ensure_ascii=False) + "\n", encoding="utf-8")

    def snapshot_content(self):
        return {path.relative_to(self.root).as_posix(): path.read_bytes()
                for path in sorted(self.root.rglob("*"))
                if path.is_file() and "data" not in path.relative_to(self.root).parts}

    def run_crash(self, body):
        result = subprocess.run([sys.executable, "-c", """
import os, sys
from pathlib import Path
from scripts import migrate_v1_to_v2 as migration
from scripts.import_batch import prepare
from xc.repository import Repository
root, batch = map(Path, sys.argv[1:])
""" + body, str(self.root), str(self.batch)], cwd=ROOT, timeout=180,
                                capture_output=True)
        self.assertEqual(result.returncode, 73, result.stderr)

    def test_crash_after_replace_allows_explicit_recovery_and_retry(self):
        self.seed_batch()
        before = self.snapshot_content()
        self.run_crash("""
changes, originals, _ = prepare(root, batch)
replace = migration.replace
def interrupt(path, data):
    replace(path, data)
    os._exit(73)
migration.replace = interrupt
migration.apply(root, changes, originals, validate_candidate=True)
""")
        directory = self.root / "data/file-transactions"
        transactions = pending(directory)
        self.assertEqual(len(transactions), 1)
        self.assertNotEqual(self.snapshot_content(), before)
        self.assertEqual(rollback(self.root, directory, transactions[0][0]), [])
        self.assertEqual(pending(directory), [])
        self.assertEqual(self.snapshot_content(), before)
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(ValidationService(self.root).validate().errors, [])

    def test_crash_before_index_commit_preserves_previous_snapshot(self):
        self.seed_batch()
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        old = repo.refresh()
        self.assertFalse(old.errors)
        questions = repo.search("question", drafts=True, limit=-1)
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        self.run_crash("""
import sqlite3
connect = sqlite3.connect
def traced(*args, **kwargs):
    conn = connect(*args, **kwargs)
    def trace(sql):
        if sql.startswith("INSERT OR REPLACE INTO metadata"):
            os._exit(73)
    conn.set_trace_callback(trace)
    return conn
sqlite3.connect = traced
Repository(root, root / "data/index.sqlite3").refresh(full=True)
""")
        with closing(sqlite3.connect(repo.database)) as conn:
            self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            revision = conn.execute("SELECT value FROM metadata WHERE key='revision'").fetchone()[0]
            self.assertEqual(json.loads(revision), old.revision)
        self.assertEqual(repo.search("question", drafts=True, limit=-1), questions)
        self.assertEqual(repo.refresh(full=True).revision, old.revision + 1)
        self.assertGreater(len(repo.search("question", drafts=True, limit=-1)), len(questions))

    def test_disk_write_failure_mid_apply_rolls_back_and_clears_journal(self):
        self.seed_batch()
        changes, originals, _ = prepare(self.root, self.batch)
        before = self.snapshot_content()
        real_replace = __import__("scripts.migrate_v1_to_v2", fromlist=["replace"]).replace
        calls = []

        def failing_replace(path, data):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("磁盘已满")
            real_replace(path, data)

        with patch("scripts.migrate_v1_to_v2.replace", side_effect=failing_replace):
            with self.assertRaises(OSError):
                apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(len(calls), 2)
        self.assertEqual(pending(self.root / "data/file-transactions"), [])
        self.assertEqual(self.snapshot_content(), before)
        self.assertEqual(ValidationService(self.root).validate().errors, [])

        # 失败恢复后同一批次可重试并原子落盘。
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(ValidationService(self.root).validate().errors, [])
        self.assertFalse(pending(self.root / "data/file-transactions"))

    def test_index_publish_failure_keeps_previous_revision_and_entries(self):
        self.seed_batch()
        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        status = repo.refresh()
        self.assertEqual(status.errors, ())
        before_revision = status.revision
        before_questions = repo.search("question", drafts=True, limit=-1)
        before_papers = repo.search("paper", drafts=True, limit=-1)
        self.assertTrue(before_papers)

        original_derived = repo._derived_rows

        def broken(result):
            derived = original_derived(result)
            if derived["paper_occurrences"]:
                derived["paper_occurrences"] = [*derived["paper_occurrences"],
                                                derived["paper_occurrences"][0]]
            return derived

        with patch.object(repo, "_derived_rows", side_effect=broken):
            with self.assertRaises(sqlite3.IntegrityError):
                repo.refresh(full=True)
        with closing(sqlite3.connect(repo.database)) as conn:
            revision = json.loads(conn.execute(
                "SELECT value FROM metadata WHERE key='revision'").fetchone()[0])
        self.assertEqual(revision, before_revision)
        self.assertEqual(repo.search("question", drafts=True, limit=-1), before_questions)
        self.assertEqual(repo.search("paper", drafts=True, limit=-1), before_papers)

        # 故障解除后可以继续原子发布下一修订。
        status = repo.refresh(full=True)
        self.assertEqual(status.errors, ())
        self.assertTrue(status.updated)
        self.assertEqual(status.revision, before_revision + 1)

    def test_active_exam_snapshot_stays_frozen_while_index_changes(self):
        self.seed_batch()
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(repo.refresh().errors, ())
        training = TrainingService(self.root / "data/user.sqlite3")
        exams = ExamService(training, repo)
        with patch("xc.exams.time.time", return_value=1000):
            session = exams.start("PAPER-ORIGINAL-000001", drafts=True)
            state = exams.state(session)
            original_ids = [item["id"] for item in state["questions"]]
            first = state["questions"][0]["id"]
            self.assertTrue(exams.save(session, first, "A"))

        changes, originals, _ = prepare(self.root, self.batch)
        apply(self.root, changes, originals, validate_candidate=True)
        self.assertEqual(repo.refresh(full=True).errors, ())
        self.assertIsNotNone(repo.get("question", "Q-BATCH-NA-000001", drafts=True))

        with patch("xc.exams.time.time", return_value=1000):
            frozen = exams.state(session)
            self.assertEqual([item["id"] for item in frozen["questions"]], original_ids)
            self.assertEqual(frozen["answers"][first], "A")
            self.assertTrue(exams.save(session, frozen["questions"][1]["id"], "A"))
            final = exams.state(session, submit=True)
            self.assertTrue(final["submitted"])
            self.assertEqual(final["answers"][first], "A")


if __name__ == "__main__":
    unittest.main()
