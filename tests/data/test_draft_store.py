"""草稿文件适配器测试；桌面客户端与 Xournal++ 共用该适配器，真实导出在缺少 Xournal++ 时跳过。"""
import gzip
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import draft_store as store_module  # noqa: E402


class DraftStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.store = store_module.DraftStore(base / 'drafts', base / 'previews', None)

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_invalid_question_id(self):
        for bad in ['', '../secret', 'a/b', 'x' * 80, '中文', 'Q 1']:
            with self.assertRaises(store_module.NotFound):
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
        with self.assertRaises(store_module.Unavailable):
            self.store.render('Q-TEST-000003')
        with self.assertRaises(store_module.Unavailable):
            self.store.open_in_xournalpp('Q-TEST-000003')

    def test_render_writes_preview_atomically(self):
        store = store_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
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
        store = store_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        store.run_export = lambda command: (1, 'XML Parser error')
        with self.assertRaises(store_module.DraftError) as context:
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


class RealXournalppTest(unittest.TestCase):
    """真实导出：需要本机 Xournal++，找不到时跳过。"""

    def test_export_preview_with_real_binary(self):
        exe = store_module.find_xournalpp()
        if not exe:
            self.skipTest('未找到 Xournal++，跳过真实导出测试')
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            store = store_module.DraftStore(base / 'drafts', base / 'previews', exe)
            state = store.render('Q-REAL-000001')
            self.assertFalse(state['stale'])
            data = store.preview_path('Q-REAL-000001').read_bytes()
            self.assertEqual(data[:8], b'\x89PNG\r\n\x1a\n')
            self.assertGreater(len(data), 1000)


if __name__ == '__main__':
    unittest.main()
