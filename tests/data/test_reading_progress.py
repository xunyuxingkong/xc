import hashlib
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from xc.learning.progress import ReadingProgress, content_revision


def node(**meta):
    base = {'id': 'N1', 'module': 'quantitative', 'status': 'draft', 'title': '增长率'}
    base.update(meta)
    return {'meta': base, 'body': '原文'}


class ReadingProgressTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'user.sqlite3'

    def service(self):
        return ReadingProgress(self.path)

    def test_upgrade_preserves_old_rows_and_resume_and_is_idempotent(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('CREATE TABLE old_history (value TEXT)')
            conn.execute("INSERT INTO old_history VALUES ('kept')")
        service = self.service()
        self.assertTrue(service.backup.exists())
        sample = node()
        service.mark(sample, 'read')
        service.save_resume('N1', 'quantitative', 'C1', 'section')
        again = self.service()
        self.assertIsNone(again.backup)
        self.assertEqual(again.state(sample), ('read', False))
        self.assertEqual(again.state(dict(sample, body='changed')), ('read', True))
        self.assertEqual(again.resume()['anchor'], 'section')
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT value FROM old_history').fetchone(), ('kept',))
            self.assertEqual(conn.execute('SELECT count(*) FROM reading_events').fetchone()[0], 1)
        with closing(sqlite3.connect(service.backup)) as backup:
            self.assertEqual(backup.execute('SELECT value FROM old_history').fetchone(), ('kept',))

    def test_invalid_status_does_not_record_event(self):
        service = self.service()
        with self.assertRaises(ValueError):
            service.mark({'meta': {}, 'body': ''}, 'invalid')
        with closing(sqlite3.connect(self.path)) as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM reading_events').fetchone()[0], 0)

    def test_adding_related_questions_keeps_reading_progress_valid(self):
        service = self.service()
        before = node()
        service.mark(before, 'read')
        after = node()
        after['meta']['question_ids'] = ['Q-1', 'Q-2']
        after['meta']['methods'] = ['M-004']
        after['meta']['related_nodes'] = ['N9']
        after['meta']['aliases'] = ['增长率计算']
        after['meta']['version'] = 9
        record = service.progress(after)
        self.assertEqual(record['state'], 'read')
        self.assertIs(record['content_changed'], False)

    def test_publish_state_change_is_reported_separately(self):
        service = self.service()
        service.mark(node(), 'read')
        record = service.progress(node(status='published'))
        self.assertEqual(record['state'], 'read')
        self.assertIs(record['content_changed'], False)
        self.assertTrue(record['status_changed'])
        self.assertEqual(record['recorded_status'], 'draft')

    def test_content_fields_still_invalidate(self):
        service = self.service()
        service.mark(node(), 'read')
        for change in ({'title': '新的标题'}, {'difficulty': 3}, {'kind': 'formula'}):
            record = service.progress(node(**change))
            self.assertTrue(record['content_changed'], change)
        with_rules = node()
        with_rules['meta']['rules'] = [{'id': 'R1', 'statement': '新增规则'}]
        self.assertTrue(service.progress(with_rules)['content_changed'])
        self.assertTrue(service.progress(dict(node(), body='改写后的正文'))['content_changed'])

    def test_legacy_revision_is_unchecked_not_stale(self):
        service = self.service()
        sample = node()
        legacy = hashlib.sha256(json.dumps(
            {'body': sample['body'], 'meta': sample['meta']}, ensure_ascii=False,
            sort_keys=True).encode('utf-8')).hexdigest()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('''INSERT INTO reading_state(node_id,module,state,content_revision,content_status)
                            VALUES (?,?,?,?,?)''',
                         ('N1', 'quantitative', 'read', legacy, 'draft'))
        record = service.progress(sample)
        self.assertEqual(record['state'], 'read')
        self.assertIsNone(record['content_changed'])
        self.assertEqual(record['revision_kind'], 'legacy')
        # Marking again upgrades the stored revision without losing the record.
        service.mark(sample, 'read')
        self.assertEqual(service.progress(sample)['revision_kind'], 'current')
        self.assertIs(service.progress(sample)['content_changed'], False)


class ContentRevisionTests(unittest.TestCase):
    def test_revision_is_tagged_and_ignores_backlinks(self):
        self.assertTrue(content_revision(node()).startswith('v2:'))
        plain, linked = node(), node()
        linked['meta']['question_ids'] = ['Q-1']
        self.assertEqual(content_revision(plain), content_revision(linked))

    def test_revision_changes_with_body(self):
        self.assertNotEqual(content_revision(node()), content_revision(dict(node(), body='新正文')))
