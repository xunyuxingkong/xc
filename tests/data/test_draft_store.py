"""草稿文件适配器测试；桌面客户端与 Xournal++ 共用该适配器，真实导出在缺少 Xournal++ 时跳过。"""
import gzip
import os
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import draft_store as store_module  # noqa: E402


def png(pixels=b'\x00\x00\x00\x00'):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b''))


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

    def test_selected_executable_is_version_checked(self):
        valid = SimpleNamespace(returncode=0, stdout='xournalpp 1.3.8\n', stderr='')
        with patch.object(store_module.subprocess, 'run', return_value=valid) as run:
            path, version = store_module.inspect_xournalpp(sys.executable)
        self.assertEqual(path, str(Path(sys.executable).resolve()))
        self.assertEqual(version, 'xournalpp 1.3.8')
        self.assertEqual(run.call_args.args[0], [path, '--version'])
        invalid = SimpleNamespace(returncode=0, stdout='another program', stderr='')
        with patch.object(store_module.subprocess, 'run', return_value=invalid):
            with self.assertRaisesRegex(ValueError, '有效的 Xournal'):
                store_module.inspect_xournalpp(sys.executable)

    def test_recovery_file_detection_does_not_modify_it(self):
        base = Path(self.temp.name) / 'local'
        recovery = base / 'Xournal++' / 'emergencysave.xopp'
        recovery.parent.mkdir(parents=True)
        recovery.write_bytes(b'unsaved draft')
        self.assertEqual(store_module.xournal_recovery_file(base), recovery)
        self.assertEqual(recovery.read_bytes(), b'unsaved draft')

    def test_render_writes_preview_atomically(self):
        store = store_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        calls = []

        def fake_export(command):
            calls.append(command)
            Path(command[2]).write_bytes(png())
            return 0, 'ok'

        store.run_export = fake_export
        state = store.render('Q-TEST-000004')
        self.assertTrue(state['preview_updated_at'])
        self.assertFalse(state['stale'])
        self.assertEqual(len(calls), 1)
        self.assertIn('--export-range=1', calls[0])
        self.assertTrue(store.preview_path('Q-TEST-000004').is_file())
        self.assertFalse(list(store.previews.glob('*.tmp.png')), '不应残留临时文件')

    def test_corrupt_export_does_not_replace_existing_preview(self):
        store = store_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        target = store.preview_path('Q-TEST-000010')
        target.write_bytes(png())
        def fake_export(command):
            Path(command[2]).write_bytes(png()[:-4])
            return 0, ''
        store.run_export = fake_export
        with patch.object(store_module.time, 'sleep'):
            with self.assertRaisesRegex(store_module.DraftError, '损坏或不完整'):
                store.render('Q-TEST-000010')
        self.assertEqual(target.read_bytes(), png())
        self.assertFalse(list(store.previews.glob('*.tmp.png')))

    def test_png_with_truncated_pixels_is_rejected(self):
        target = self.store.preview_path('Q-TEST-000012')
        target.write_bytes(png(b'\x00'))
        self.assertFalse(store_module.valid_png(target))

    def test_modified_draft_with_unchanged_timestamp_never_replaces_preview(self):
        store = store_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        path = store.ensure('Q-TEST-000011')
        target = store.preview_path('Q-TEST-000011')
        target.write_bytes(png())
        original = path.read_bytes()
        def fake_export(command):
            stamp = path.stat().st_mtime_ns
            current = path.read_bytes()
            path.write_bytes(bytes([current[0] ^ 1]) + current[1:])
            os.utime(path, ns=(stamp, stamp))
            Path(command[2]).write_bytes(png())
            return 0, ''
        store.run_export = fake_export
        with patch.object(store_module.time, 'sleep'):
            with self.assertRaisesRegex(store_module.DraftError, '草稿已变化'):
                store.render('Q-TEST-000011')
        self.assertEqual(target.read_bytes(), png())
        self.assertNotEqual(path.read_bytes(), original)

    def test_same_timestamp_change_marks_preview_stale(self):
        store = store_module.DraftStore(self.store.drafts, self.store.previews, Path(sys.executable))
        def fake_export(command):
            Path(command[2]).write_bytes(png())
            return 0, ''
        store.run_export = fake_export
        initial = store.render('Q-TEST-000013')
        path = store.path('Q-TEST-000013')
        stamp = path.stat().st_mtime_ns
        original = path.read_bytes()
        path.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        os.utime(path, ns=(stamp, stamp))
        changed = store.state('Q-TEST-000013')
        self.assertTrue(changed['stale'])
        self.assertNotEqual(initial['source_hash'], changed['source_hash'])
        store.reset('Q-TEST-000013')
        self.assertFalse(store.preview_revision_path('Q-TEST-000013').exists())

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
