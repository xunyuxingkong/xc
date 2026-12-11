import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from xc.learning.progress import ReadingProgress


class ReadingProgressTests(unittest.TestCase):
    def test_upgrade_preserves_old_rows_and_resume_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'user.sqlite3'
            with closing(sqlite3.connect(path)) as conn, conn:
                conn.execute('CREATE TABLE old_history (value TEXT)')
                conn.execute("INSERT INTO old_history VALUES ('kept')")
            service = ReadingProgress(path)
            self.assertTrue(service.backup.exists())
            node = {'meta': {'id': 'N1', 'module': 'quantitative', 'status': 'draft'}, 'body': 'original'}
            service.mark(node, 'read')
            service.save_resume('N1', 'quantitative', 'C1', 'section')
            again = ReadingProgress(path)
            self.assertIsNone(again.backup)
            self.assertEqual(again.state(node), ('read', False))
            self.assertEqual(again.state(dict(node, body='changed')), ('read', True))
            self.assertEqual(again.resume()['anchor'], 'section')
            with closing(sqlite3.connect(path)) as conn:
                self.assertEqual(conn.execute('SELECT value FROM old_history').fetchone(), ('kept',))
                self.assertEqual(conn.execute('SELECT count(*) FROM reading_events').fetchone()[0], 1)
            with closing(sqlite3.connect(service.backup)) as backup:
                self.assertEqual(backup.execute('SELECT value FROM old_history').fetchone(), ('kept',))

    def test_invalid_status_does_not_record_event(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'user.sqlite3'
            service = ReadingProgress(path)
            with self.assertRaises(ValueError):
                service.mark({'meta': {}, 'body': ''}, 'invalid')
            with closing(sqlite3.connect(path)) as conn:
                self.assertEqual(conn.execute('SELECT count(*) FROM reading_events').fetchone()[0], 0)
