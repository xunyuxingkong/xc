"""草稿服务的数据与接口测试；不依赖浏览器，真实导出测试在缺少 Xournal++ 时跳过。"""
import gzip
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import practice_server as server_module  # noqa: E402


def request(port, path, method='GET', headers=None):
    if method == 'POST' and headers is None:
        _, status = request(port, '/api/status')
        headers = {'X-Xingce-Session': json.loads(status)['session_token']}
    req = urllib.request.Request(f'http://127.0.0.1:{port}{path}', method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


class DraftStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.store = server_module.DraftStore(base / 'drafts', base / 'previews', None)

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_invalid_question_id(self):
        for bad in ['', '../secret', 'a/b', 'x' * 80, '中文', 'Q 1']:
            with self.assertRaises(server_module.NotFound):
                self.store.validate(bad)

    def test_creates_readable_template(self):
        path = self.store.ensure('Q-TEST-000001')
        self.assertTrue(path.is_file())
        xml = gzip.decompress(path.read_bytes()).decode('utf-8')
        self.assertIn('<page', xml)
        self.assertIn('Q-TEST-000001', xml)
        self.assertIn('style="graph"', xml)
        self.assertEqual(path.read_bytes(), self.store.template('Q-TEST-000001'), '模板应可重复生成')

    def test_state_reports_missing_and_stale(self):
        state = self.store.state('Q-TEST-000002')
        self.assertFalse(state['exists'])
        self.assertIsNone(state['updated_at'])
        self.assertFalse(state['stale'])
        self.store.ensure('Q-TEST-000002')
        state = self.store.state('Q-TEST-000002')
        self.assertTrue(state['exists'])
        self.assertTrue(state['stale'], '没有预览时应标记为待更新')
        self.store.preview_path('Q-TEST-000002').write_bytes(b'\x89PNG\r\n\x1a\n')
        self.assertFalse(self.store.state('Q-TEST-000002')['stale'])

    def test_render_requires_xournalpp(self):
        with self.assertRaises(server_module.Unavailable):
            self.store.render('Q-TEST-000003')
        with self.assertRaises(server_module.Unavailable):
            self.store.open_in_xournalpp('Q-TEST-000003')

    def test_render_writes_preview_atomically(self):
        store = server_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        calls = []

        def fake_export(command):
            calls.append(command)
            Path(command[2]).write_bytes(b'\x89PNG\r\n\x1a\n')
            return 0, 'ok'

        store.run_export = fake_export
        state = store.render('Q-TEST-000004')
        self.assertTrue(state['preview_updated_at'])
        self.assertFalse(state['stale'])
        self.assertEqual(len(calls), 1)
        self.assertIn('--export-range=1', calls[0])
        self.assertTrue(store.preview_path('Q-TEST-000004').is_file())
        self.assertFalse(list(store.previews.glob('*.tmp.png')), '不应残留临时文件')

    def test_render_failure_is_reported(self):
        store = server_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        store.run_export = lambda command: (1, 'XML Parser error')
        with self.assertRaises(server_module.DraftError) as context:
            store.render('Q-TEST-000005')
        self.assertIn('XML Parser error', str(context.exception))

    def test_reset_backs_up_existing_draft(self):
        path = self.store.ensure('Q-TEST-000006')
        path.write_bytes(gzip.compress(b'<xournal><page/></xournal>'))
        self.store.preview_path('Q-TEST-000006').write_bytes(b'\x89PNG\r\n\x1a\n')
        state = self.store.reset('Q-TEST-000006')
        self.assertTrue(state['exists'])
        self.assertFalse(self.store.preview_path('Q-TEST-000006').exists())
        backups = list((self.store.drafts / '.backup').glob('Q-TEST-000006-*.xopp'))
        self.assertEqual(len(backups), 1)
        self.assertIn('<page', gzip.decompress(path.read_bytes()).decode('utf-8'))


class HttpApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        base = Path(cls.temp.name)
        server_module.Handler.log_message = lambda *args, **kwargs: None
        cls.store = server_module.DraftStore(base / 'drafts', base / 'previews', None)
        cls.server = server_module.create_server('127.0.0.1', 0, cls.store)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.temp.cleanup()

    def test_status_reports_missing_xournalpp(self):
        status, body = request(self.port, '/api/status')
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertFalse(data['available'])
        self.assertIsNone(data['xournalpp'])

    def test_write_requires_same_origin_and_session_token(self):
        path = '/api/drafts/Q-HTTP-000999/create'
        self.assertEqual(request(self.port, path, 'POST', {})[0], 403)
        token = json.loads(request(self.port, '/api/status')[1])['session_token']
        headers = {'Origin': 'https://example.invalid', 'X-Xingce-Session': token}
        self.assertEqual(request(self.port, path, 'POST', headers)[0], 403)
        self.assertFalse(self.store.path('Q-HTTP-000999').exists())
        self.assertEqual(request(self.port, '/api/status', headers={'Host': 'example.invalid'})[0], 403)

    def test_draft_lifecycle(self):
        status, body = request(self.port, '/api/drafts/Q-HTTP-000001')
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)['exists'])
        status, body = request(self.port, '/api/drafts/Q-HTTP-000001/create', 'POST')
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['exists'])
        status, body = request(self.port, '/api/drafts/Q-HTTP-000001.xopp')
        self.assertEqual(status, 404, '草稿下载走 /drafts/ 前缀')
        status, body = request(self.port, '/drafts/Q-HTTP-000001.xopp')
        self.assertEqual(status, 200)
        self.assertEqual(gzip.decompress(body)[:5], b'<?xml')

    def test_render_without_xournalpp_returns_503(self):
        request(self.port, '/api/drafts/Q-HTTP-000002/create', 'POST')
        status, body = request(self.port, '/api/drafts/Q-HTTP-000002/render', 'POST')
        self.assertEqual(status, 503)
        self.assertIn('Xournal++', json.loads(body)['error'])

    def test_rejects_traversal_and_unknown_api(self):
        for path in ['/api/drafts/..%2F..%2Fsecret', '/api/drafts/..', '/api/nothing', '/drafts/..%2Fsecret.xopp']:
            status, _ = request(self.port, path)
            self.assertIn(status, (403, 404), path)

    def test_serves_frontend_static_files(self):
        status, body = request(self.port, '/frontend/practice.html')
        self.assertEqual(status, 200)
        self.assertIn('Xournal++', body.decode('utf-8'))
        status, body = request(self.port, '/')
        self.assertEqual(status, 200)
        self.assertIn('知识中心', body.decode('utf-8'))
        status, _ = request(self.port, '/.gitignore')
        self.assertEqual(status, 404, '不应暴露非页面文件')


class RealXournalppTest(unittest.TestCase):
    """真实导出：需要本机 Xournal++，找不到时跳过。"""

    def test_export_preview_with_real_binary(self):
        exe = server_module.find_xournalpp()
        if not exe:
            self.skipTest('未找到 Xournal++，跳过真实导出测试')
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            store = server_module.DraftStore(base / 'drafts', base / 'previews', exe)
            state = store.render('Q-REAL-000001')
            self.assertFalse(state['stale'])
            data = store.preview_path('Q-REAL-000001').read_bytes()
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            self.assertGreater(len(data), 1000)


if __name__ == '__main__':
    unittest.main()
