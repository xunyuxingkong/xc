"""Existing SQLite records are backed up before additive schema changes."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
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
        with closing(sqlite3.connect(backups[0])) as backup, backup:
            self.assertEqual(backup.execute('SELECT value FROM prior_records').fetchone(), ('important',))
            self.assertIsNone(backup.execute("SELECT name FROM sqlite_master WHERE name='review'").fetchone())
        with closing(sqlite3.connect(self.database)) as current, current:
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
        with closing(sqlite3.connect(self.database)) as current, current:
            self.assertEqual(current.execute('SELECT id FROM attempts').fetchone(), ('keep',))
            self.assertIsNone(current.execute("SELECT name FROM sqlite_master WHERE name='review'").fetchone())
        self.assertEqual(len(list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))), 1)

    def test_exam_position_upgrade_keeps_existing_session(self):
        training = TrainingService(self.database)
        ExamService(training, object())
        with training._connection() as conn:
            conn.execute('DROP TABLE exam_positions')
            conn.execute("DELETE FROM xc_schema_migrations WHERE component='exam_positions'")
            conn.execute("INSERT INTO exams VALUES ('old','paper','{}',1,2,2)")
        service = ExamService(training, object())
        self.assertEqual(service.latest(), 'old')
        with training._connection() as conn:
            path = conn.execute("SELECT backup_file FROM xc_schema_migrations "
                                "WHERE component='exam_positions'").fetchone()[0]
        with closing(sqlite3.connect(path)) as backup, backup:
            self.assertEqual(backup.execute('SELECT id FROM exams').fetchone(), ('old',))
            self.assertIsNone(backup.execute("SELECT name FROM sqlite_master WHERE name='exam_positions'").fetchone())

    def test_migration_preserves_structure_counts_and_key_fields(self):
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute('CREATE TABLE prior_records (id TEXT PRIMARY KEY, value TEXT)')
            conn.executemany('INSERT INTO prior_records VALUES (?, ?)',
                             [('a', '甲'), ('b', '乙'), ('c', '丙')])
        TrainingService(self.database)
        with closing(sqlite3.connect(self.database)) as current, current:
            self.assertEqual(current.execute('PRAGMA integrity_check').fetchall(), [('ok',)])
            self.assertEqual(current.execute('PRAGMA foreign_key_check').fetchall(), [])
            self.assertEqual(current.execute('SELECT id,value FROM prior_records ORDER BY id').fetchall(),
                             [('a', '甲'), ('b', '乙'), ('c', '丙')])
            tables = {row[0] for row in current.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue({'attempts', 'review', 'review_states', 'legacy_answers',
                             'favorite_questions', 'learning_plan'} <= tables)
            self.assertEqual(current.execute(
                "SELECT version FROM xc_schema_migrations WHERE component='training'").fetchone(), (3,))
        backups = list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as backup, backup:
            self.assertEqual(backup.execute('SELECT count(*) FROM prior_records').fetchone(), (3,))
            self.assertNotIn('review', {row[0] for row in backup.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")})

    def test_exam_tables_are_backed_up_and_created_idempotently(self):
        training = TrainingService(self.database)
        with training._connection() as conn:
            conn.execute("INSERT INTO legacy_answers(fingerprint,question_id,payload) VALUES ('a','q','{}')")
        ExamService(training, object())
        backups = list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as backup, backup:
            self.assertEqual(backup.execute('SELECT question_id FROM legacy_answers').fetchone(), ('q',))
            self.assertIsNone(backup.execute("SELECT name FROM sqlite_master WHERE name='exam_assets'").fetchone())
        ExamService(training, object())
        self.assertEqual(len(list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))), 1)
        with closing(sqlite3.connect(self.database)) as current, current:
            self.assertEqual(current.execute("SELECT version FROM xc_schema_migrations WHERE component='exams'").fetchone(), (1,))

    def test_cohort_migration_old_rows_stay_unknown(self):
        training = TrainingService(self.database)
        with training._connection() as conn:
            conn.execute("INSERT INTO selection_sessions(id,question_id,question_revision,module,"
                         "stage,candidate_nodes,candidate_strategies,answer_correct,unseen) VALUES "
                         "('old','Q1',1,'数量关系','completed','[]','[]',1,1)")
            conn.execute("INSERT INTO question_exposures(question_id,source) VALUES ('Q1','legacy')")
            conn.execute("DROP TABLE assessment_cohorts")
            conn.execute("DROP INDEX IF EXISTS selection_sessions_cohort")
            for column in ("cohort_id", "outcome", "exited_at"):
                conn.execute(f"ALTER TABLE selection_sessions DROP COLUMN {column}")
            for column in ("root_id", "learner_id", "entry_point", "shown_scope"):
                conn.execute(f"ALTER TABLE question_exposures DROP COLUMN {column}")
        TrainingService(self.database)
        TrainingService(self.database)  # idempotent
        with closing(sqlite3.connect(self.database)) as conn, conn:
            self.assertEqual(conn.execute(
                "SELECT cohort_id,outcome,exited_at FROM selection_sessions WHERE id='old'"
            ).fetchone(), (None, None, None))
            self.assertEqual(conn.execute(
                "SELECT root_id,learner_id,entry_point,shown_scope FROM question_exposures"
            ).fetchone(), (None, None, None, None))
            self.assertIsNotNone(conn.execute(
                "SELECT name FROM sqlite_master WHERE name='assessment_cohorts'").fetchone())
