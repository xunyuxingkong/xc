"""Explicit reading events stored alongside the existing learning records."""
import hashlib
import json
import sqlite3
from contextlib import closing

from ..schema_migration import backup_before_schema_change


def content_revision(node):
    content = json.dumps({'body': node['body'], 'meta': node['meta']}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(content.encode('utf-8')).hexdigest()


class ReadingProgress:
    def __init__(self, database):
        self.database = database
        existed = database.exists()
        with closing(sqlite3.connect(database)) as conn:
            if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise ValueError('学习数据库完整性检查失败，未执行阅读进度迁移。')
            backup = backup_before_schema_change(conn, database,
                {'reading_state', 'reading_events', 'reading_resume'}, existed=existed)
            try:
                conn.executescript('''BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS reading_state (
                        node_id TEXT PRIMARY KEY, module TEXT NOT NULL, state TEXT NOT NULL,
                        content_revision TEXT NOT NULL, content_status TEXT NOT NULL,
                        updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE IF NOT EXISTS reading_events (
                        id INTEGER PRIMARY KEY, node_id TEXT NOT NULL, module TEXT NOT NULL,
                        state TEXT NOT NULL, content_revision TEXT NOT NULL, content_status TEXT NOT NULL,
                        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                    CREATE TABLE IF NOT EXISTS reading_resume (
                        id INTEGER PRIMARY KEY CHECK(id=1), node_id TEXT NOT NULL,
                        module TEXT NOT NULL, chapter_id TEXT, anchor TEXT);
                    COMMIT;''')
            except Exception:
                conn.rollback()
                raise
            self.backup = backup

    def mark(self, node, state):
        if state not in ('read', 'review'):
            raise ValueError('无效阅读状态')
        meta = node['meta']
        values = (meta['id'], meta['module'], state, content_revision(node), meta['status'])
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute('INSERT INTO reading_events(node_id,module,state,content_revision,content_status) VALUES (?,?,?,?,?)', values)
            conn.execute('''INSERT INTO reading_state(node_id,module,state,content_revision,content_status)
                VALUES (?,?,?,?,?) ON CONFLICT(node_id) DO UPDATE SET module=excluded.module,
                state=excluded.state, content_revision=excluded.content_revision,
                content_status=excluded.content_status, updated_at=CURRENT_TIMESTAMP''', values)

    def state(self, node):
        with closing(sqlite3.connect(self.database)) as conn:
            row = conn.execute('SELECT state,content_revision FROM reading_state WHERE node_id=?',
                               (node['meta']['id'],)).fetchone()
        return (row[0], row[1] != content_revision(node)) if row else (None, False)

    def save_resume(self, node_id, module, chapter_id=None, anchor=None):
        with closing(sqlite3.connect(self.database)) as conn, conn:
            conn.execute('INSERT OR REPLACE INTO reading_resume(id,node_id,module,chapter_id,anchor) VALUES (1,?,?,?,?)',
                         (node_id, module, chapter_id, anchor))

    def resume(self):
        with closing(sqlite3.connect(self.database)) as conn:
            row = conn.execute('SELECT node_id,module,chapter_id,anchor FROM reading_resume WHERE id=1').fetchone()
        return dict(zip(('node_id', 'module', 'chapter_id', 'anchor'), row)) if row else None

    def course_counts(self, snapshot, module):
        from .scope import LearningScope
        books = snapshot.curricula(LearningScope(module=module, drafts=True))
        visible = {n['meta']['id']: n for n in snapshot.nodes(LearningScope(module=module, drafts=True))}
        published, draft = set(), set()
        for book in books:
            for chapter in book['chapters']:
                for identifier in chapter.get('required_node_ids', []):
                    node = visible.get(identifier)
                    if node:
                        target = published if book['status'] == 'published' and node['meta']['status'] == 'published' else draft
                        target.add(identifier)
        draft -= published
        with closing(sqlite3.connect(self.database)) as conn:
            read = {row[0] for row in conn.execute("SELECT node_id FROM reading_state WHERE state='read'")}
        return {'published_read': len(published & read), 'published_total': len(published),
                'draft_read': len(draft & read), 'draft_total': len(draft)}
