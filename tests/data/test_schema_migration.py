"""Existing SQLite records are backed up before additive schema changes."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from xc.exams import ExamService
from xc.training import TrainingService


class SchemaMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'user.sqlite3'

    def test_existing_database_is_backed_up_before_new_tables(self):
        conn = sqlite3.connect(self.database)
        conn.execute('CREATE TABLE prior_records (value TEXT)')
        conn.execute("INSERT INTO prior_records VALUES ('important')")
        conn.commit()
        conn.close()
        TrainingService(self.database)
        backups = list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with sqlite3.connect(backups[0]) as backup:
            self.assertEqual(backup.execute('SELECT value FROM prior_records').fetchone(), ('important',))
            self.assertIsNone(backup.execute("SELECT name FROM sqlite_master WHERE name='review'").fetchone())
        with sqlite3.connect(self.database) as current:
            self.assertEqual(current.execute('SELECT value FROM prior_records').fetchone(), ('important',))
            self.assertIsNotNone(current.execute("SELECT name FROM sqlite_master WHERE name='review'").fetchone())
            version, backup_file = current.execute("SELECT version,backup_file FROM xc_schema_migrations WHERE component='training'").fetchone()
            self.assertEqual(version, 3)
            self.assertEqual(Path(backup_file), backups[0])
        TrainingService(self.database)
        self.assertEqual(len(list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))), 1)

    def test_failed_migration_rolls_back_and_keeps_backup(self):
        conn = sqlite3.connect(self.database)
        conn.execute('CREATE TABLE attempts (id TEXT PRIMARY KEY)')
        conn.execute("INSERT INTO attempts VALUES ('keep')")
        conn.commit()
        conn.close()
        with self.assertRaises(sqlite3.OperationalError):
            TrainingService(self.database)
        with sqlite3.connect(self.database) as current:
            self.assertEqual(current.execute('SELECT id FROM attempts').fetchone(), ('keep',))
            self.assertIsNone(current.execute("SELECT name FROM sqlite_master WHERE name='review'").fetchone())
        self.assertEqual(len(list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))), 1)

    def test_exam_tables_are_backed_up_and_created_idempotently(self):
        training = TrainingService(self.database)
        with training._connection() as conn:
            conn.execute("INSERT INTO legacy_answers(fingerprint,question_id,payload) VALUES ('a','q','{}')")
        ExamService(training, object())
        backups = list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with sqlite3.connect(backups[0]) as backup:
            self.assertEqual(backup.execute('SELECT question_id FROM legacy_answers').fetchone(), ('q',))
            self.assertIsNone(backup.execute("SELECT name FROM sqlite_master WHERE name='exam_assets'").fetchone())
        ExamService(training, object())
        self.assertEqual(len(list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))), 1)
        with sqlite3.connect(self.database) as current:
            self.assertEqual(current.execute("SELECT version FROM xc_schema_migrations WHERE component='exams'").fetchone(), (1,))
