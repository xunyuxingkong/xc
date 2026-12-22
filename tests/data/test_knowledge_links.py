"""Link resolution and reverse-link cache on isolated index snapshots."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from xc.knowledge_links import build_links, index_links
from xc.repository import Repository, canonical


def node(identifier, title, path, body='', aliases=(), related=(), status='published'):
    return {'meta': {'id': identifier, 'title': title, 'aliases': list(aliases),
                     'related_nodes': list(related), 'prerequisites': [], 'status': status},
            'path': path, 'body': body}


class KnowledgeLinkTests(unittest.TestCase):
    def test_alias_anchor_paths_redirect_and_ambiguous_names(self):
        a = node('A', '起点', 'knowledge/folder/A.md',
                 '[[别称#标题|说明]] [[other/B.md]] [[../other/B]] [[重复]] [[../../outside/secret]]',
                 related=['OLD'])
        b = node('B', '目标', 'knowledge/other/B.md', aliases=['别称'])
        c = node('C', '重复', 'knowledge/other/C.md')
        d = node('D', '重复', 'knowledge/other/D.md')
        forward, backward = build_links([a, b, c, d], {'OLD': 'B'})
        self.assertEqual(forward['A'], {'B'})
        self.assertEqual(backward['B'], {'A'})
        self.assertEqual(backward['C'], set())
        self.assertEqual(backward['D'], set())

    def test_cache_uses_revision_and_visible_status(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            repo = Repository(root, root / 'index.sqlite3')
            a = node('A', '起点', 'knowledge/A.md', '[[B]]')
            b = node('B', '目标', 'knowledge/B.md', status='draft')
            conn = repo._connect()
            with conn:
                conn.executemany('INSERT INTO metadata VALUES (?,?)', [
                    ('revision', canonical(1)), ('fingerprint', canonical('first')),
                    ('redirects', canonical({'OLD': 'B'})),
                    ('root_id', canonical(repo._root_id))])
                for item in (a, b):
                    meta = item['meta']
                    conn.execute('INSERT INTO entries VALUES (?,?,?,?,?,?,?)',
                                 ('node', meta['id'], 'quantitative', meta['status'],
                                  meta['title'], meta['title'], canonical(item)))
            conn.close()
            with patch('xc.repository.index_links', wraps=index_links) as build:
                self.assertEqual(repo.links('A', drafts=True), (['B'], []))
                self.assertEqual(repo.links('OLD', drafts=True), ([], ['A']))
                self.assertEqual(build.call_count, 1)
                self.assertEqual(repo.links('A'), ([], []))
                self.assertEqual(build.call_count, 2)
                conn = repo._connect()
                with conn:
                    conn.execute("UPDATE metadata SET value=? WHERE key='revision'", (canonical(2),))
                    conn.execute("UPDATE metadata SET value=? WHERE key='fingerprint'", (canonical('second'),))
                    a['body'] = ''
                    conn.execute("UPDATE entries SET payload=? WHERE kind='node' AND id='A'", (canonical(a),))
                conn.close()
                self.assertEqual(repo.links('A', drafts=True), ([], []))
                self.assertEqual(build.call_count, 3)


if __name__ == '__main__':
    unittest.main()
