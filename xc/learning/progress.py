"""Explicit reading events stored alongside the existing learning records.

Two independent facts are kept apart on purpose:

* whether the text a reader actually read has changed (content revision), and
* whether the node has been re-published or moved back to draft (publish state).

Only the first one may invalidate a reading record. Backlinks such as
``question_ids`` and navigation fields such as ``related_nodes`` change without
the text changing, so they are excluded from the revision. A revision written by
the previous algorithm cannot be compared with the current one; those rows are
reported as *unchecked* instead of being silently treated as stale.
"""
import hashlib
import json
import sqlite3
from contextlib import closing

from ..schema_migration import backup_before_schema_change

# Bump when the set of fields below changes; stored revisions carry the tag so
# rows written by an older algorithm are recognisable.
REVISION_ALGORITHM = "v2"
# Meta fields a reader actually sees. Everything else (status, question_ids,
# methods, prerequisites, related_nodes, aliases, keywords, source_refs,
# version) is navigation, provenance or publish state and must not invalidate a
# reading record.
READING_CONTENT_FIELDS = (
    "title", "kind", "difficulty", "target_time_seconds", "formulas", "rules", "learning",
)


def content_revision(node):
    meta = node.get("meta", {})
    content = {
        "algorithm": REVISION_ALGORITHM,
        "body": node.get("body", ""),
        "meta": {key: meta[key] for key in READING_CONTENT_FIELDS if key in meta},
    }
    digest = hashlib.sha256(
        json.dumps(content, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
    return f"{REVISION_ALGORITHM}:{digest}"


def is_legacy_revision(value):
    return not isinstance(value, str) or not value.startswith(f"{REVISION_ALGORITHM}:")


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

    def progress(self, node):
        """Reading record split into content drift and publish-state drift."""
        with closing(sqlite3.connect(self.database)) as conn:
            row = conn.execute('SELECT state,content_revision,content_status FROM reading_state WHERE node_id=?',
                               (node['meta']['id'],)).fetchone()
        if not row:
            return {'state': None, 'content_changed': False, 'status_changed': False,
                    'revision_kind': 'current', 'recorded_status': None}
        state, stored, status = row
        legacy = is_legacy_revision(stored)
        return {'state': state,
                'content_changed': None if legacy else stored != content_revision(node),
                'status_changed': status != node['meta']['status'],
                'revision_kind': 'legacy' if legacy else 'current',
                'recorded_status': status}

    def state(self, node):
        """``(state, content_changed)``; ``content_changed`` is None for legacy rows."""
        record = self.progress(node)
        return record['state'], record['content_changed']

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
