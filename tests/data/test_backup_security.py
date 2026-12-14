"""备份归档安全性、恢复中断与数据完整性回归（Agent A / 计划 §5）。"""
import hashlib
import json
import os
import sqlite3
import tempfile
import unittest
import warnings
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo, BadZipFile

from scripts import backup_v2_baseline as backup
from scripts.backup_v2_baseline import extract_archive, snapshot, verify

ROOT = Path(__file__).resolve().parents[2]


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _archive(path, entries, manifest=None):
    """entries: {name: bytes}; manifest 省略时按 entries 自动生成。"""
    if manifest is None:
        manifest = {'version': 1, 'created_at': '2026-12-15T00:00:00+00:00',
                    'sha256': {name: _sha(data) for name, data in entries.items()},
                    'omitted': []}
    with ZipFile(path, 'w', compression=ZIP_DEFLATED) as output:
        for name, data in entries.items():
            output.writestr(name, data)
        output.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False))
    return path


class BackupSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.archive = self.root / 'candidate.zip'
        self.destination = self.root / 'restored'

    def _extract(self, expected_manifest=None):
        return extract_archive(self.archive, self.destination,
                               expected_manifest=expected_manifest)

    # ---- 5.2 归档路径与清单安全 ----
    def test_rejects_traversal_absolute_drive_and_backslash_paths(self):
        # zipfile 在 Windows 会把写入名中的反斜杠规范化，反斜杠路径单独在下方测试。
        unsafe = ['../escape.txt', 'data/../../escape.txt', '/absolute.txt',
                  'C:/escape.txt', 'C:escape.txt']
        for name in unsafe:
            with self.subTest(name=name):
                destination = self.root / ('out-' + str(unsafe.index(name)))
                _archive(self.archive, {name: b'payload'})
                with self.assertRaisesRegex(ValueError, '归档路径不安全'):
                    extract_archive(self.archive, destination)
                self.assertFalse(destination.exists())
                self.assertFalse((self.root / 'escape.txt').exists())

    def test_rejects_backslash_name_supplied_by_manifest(self):
        _archive(self.archive, {'drafts/a.md': b'a'})
        manifest = {'version': 1, 'sha256': {'drafts\\a.md': _sha(b'a')}, 'omitted': []}
        with patch.object(backup, 'verify', return_value=manifest):
            with self.assertRaisesRegex(ValueError, '归档路径不安全'):
                self._extract()
        self.assertFalse(self.destination.exists())

    def test_rejects_duplicate_zip_entries(self):
        with ZipFile(self.archive, 'w') as output:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                output.writestr('drafts/a.md', b'first')
                output.writestr('drafts/a.md', b'second')
            output.writestr('manifest.json', json.dumps({
                'version': 1, 'sha256': {'drafts/a.md': _sha(b'first')}, 'omitted': []}))
        with self.assertRaisesRegex(ValueError, '归档文件清单不匹配'):
            verify(self.archive)
        with self.assertRaisesRegex(ValueError, '归档文件清单不匹配'):
            self._extract()
        self.assertFalse(self.destination.exists())

    def test_rejects_missing_extra_and_mismatched_manifest_entries(self):
        cases = [
            ('missing', {'drafts/a.md': b'a'},
             {'version': 1, 'sha256': {'drafts/a.md': _sha(b'a'),
                                       'drafts/ghost.md': _sha(b'ghost')}, 'omitted': []}),
            ('extra', {'drafts/a.md': b'a', 'drafts/extra.md': b'b'},
             {'version': 1, 'sha256': {'drafts/a.md': _sha(b'a')}, 'omitted': []}),
            ('hash', {'drafts/a.md': b'a'},
             {'version': 1, 'sha256': {'drafts/a.md': _sha(b'tampered')}, 'omitted': []}),
        ]
        for label, entries, manifest in cases:
            with self.subTest(case=label):
                _archive(self.archive, entries, manifest)
                with self.assertRaises(ValueError):
                    verify(self.archive)
                self.assertFalse(self.destination.exists())

    def test_symlink_entry_is_materialised_as_data_not_followed(self):
        info = ZipInfo('drafts/link.md')
        info.external_attr = (0o120777 << 16)  # S_IFLNK
        with ZipFile(self.archive, 'w') as output:
            output.writestr(info, '../../outside.txt')
            output.writestr('manifest.json', json.dumps({
                'version': 1, 'sha256': {'drafts/link.md': _sha(b'../../outside.txt')},
                'omitted': []}))
        self._extract()
        restored = self.destination / 'drafts/link.md'
        self.assertFalse(restored.is_symlink())
        self.assertEqual(restored.read_bytes(), b'../../outside.txt')
        self.assertFalse((self.root / 'outside.txt').exists())

    def test_directory_entry_with_child_does_not_publish_partial_tree(self):
        entries = {'drafts/': b'', 'drafts/child.md': b'child'}
        _archive(self.archive, entries)
        with self.assertRaises((OSError, ValueError)):
            self._extract()
        self.assertFalse(self.destination.exists())

    def test_rejects_empty_corrupt_and_disguised_database(self):
        samples = [('empty', b''), ('corrupt', b'not a database at all'),
                   ('fake-header', b'SQLite format 3\x00' + b'\x00' * 512)]
        for label, content in samples:
            with self.subTest(case=label):
                _archive(self.archive, {'data/user.sqlite3': content})
                with self.assertRaisesRegex(ValueError, 'SQLite|为空'):
                    self._extract()
                self.assertFalse(self.destination.exists())

    def test_high_compression_ratio_large_entry_verifies_and_extracts(self):
        payload = b'\x00' * (12 * 1024 * 1024)
        _archive(self.archive, {'drafts/large.xopp': payload})
        self.assertEqual(verify(self.archive)['sha256']['drafts/large.xopp'], _sha(payload))
        self._extract()
        self.assertEqual((self.destination / 'drafts/large.xopp').read_bytes(), payload)
        self.assertLess(self.archive.stat().st_size, 1024 * 1024)

    def test_corrupt_archive_is_rejected_without_destination(self):
        _archive(self.archive, {'drafts/a.md': b'a'})
        self.archive.write_bytes(self.archive.read_bytes()[:24])
        with self.assertRaises((BadZipFile, ValueError, OSError)):
            self._extract()
        self.assertFalse(self.destination.exists())

    # ---- 5.2/5.3 中断、占用、确认变化 ----
    def test_interrupted_extraction_leaves_no_partial_directory(self):
        _archive(self.archive, {'drafts/a.md': b'a', 'drafts/b.md': b'b'})
        original = backup.file_digest
        calls = []

        def failing_digest(path):
            calls.append(path)
            if len(calls) > 1:
                raise OSError('模拟读取中断')
            return original(path)

        with patch.object(backup, 'file_digest', side_effect=failing_digest):
            with self.assertRaisesRegex(OSError, '读取中断'):
                self._extract()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.root.glob('restored*')), [])

    def test_publish_failure_leaves_no_partial_directory(self):
        _archive(self.archive, {'drafts/a.md': b'a'})
        with patch.object(backup.os, 'rename', side_effect=PermissionError('目标被占用')):
            with self.assertRaisesRegex(PermissionError, '占用'):
                self._extract()
        self.assertFalse(self.destination.exists())
        self.assertEqual(list(self.root.glob('restored*')), [])

    def test_existing_destination_is_rejected_without_touching_archive(self):
        _archive(self.archive, {'drafts/a.md': b'a'})
        self.destination.mkdir()
        marker = self.destination / 'keep.txt'
        marker.write_text('unchanged', encoding='utf-8')
        before = self.archive.read_bytes()
        with self.assertRaisesRegex(ValueError, '已存在'):
            self._extract()
        self.assertEqual(marker.read_text(encoding='utf-8'), 'unchanged')
        self.assertEqual(self.archive.read_bytes(), before)

    def test_expected_manifest_detects_archive_changed_after_confirmation(self):
        _archive(self.archive, {'drafts/a.md': b'approved'})
        approved = verify(self.archive)
        changed = dict(approved, omitted=['drafts/extra.md（确认期间变化）'])
        _archive(self.archive, {'drafts/a.md': b'approved'}, manifest=changed)
        with self.assertRaisesRegex(ValueError, '确认后发生变化'):
            self._extract(expected_manifest=approved)
        self.assertFalse(self.destination.exists())

    def test_content_change_with_same_manifest_fails_hash_check(self):
        _archive(self.archive, {'drafts/a.md': b'approved'})
        approved = verify(self.archive)
        _archive(self.archive, {'drafts/a.md': b'tampered'}, manifest=approved)
        with self.assertRaisesRegex(ValueError, 'SHA256 不匹配'):
            self._extract(expected_manifest=approved)

    # ---- 5.1 备份流程 ----
    def test_snapshot_handles_long_chinese_paths_and_stays_immutable(self):
        data = self.root / '个人 数据'
        data.mkdir()
        for directory in ('questions', 'schemas'):
            (self.root / directory).mkdir()
        database = data / 'user.sqlite3'
        with closing(sqlite3.connect(database)) as conn:
            conn.execute('CREATE TABLE answers (value TEXT)')
            conn.execute("INSERT INTO answers VALUES ('A')")
            conn.commit()
        long_dir = self.root / 'knowledge' / '资料 一' / '章 节 二'
        long_dir.mkdir(parents=True)
        long_name = '知识点' * 24 + '.md'
        source = long_dir / long_name
        source.write_text('正文', encoding='utf-8')
        output = self.root / '备份 目录'
        archive = snapshot(self.root, output, data_dir=data)
        manifest = verify(archive)
        expected_name = ('knowledge/' + '资料 一/章 节 二/' + long_name)
        self.assertIn(expected_name, manifest['sha256'])
        before_database = archive.read_bytes()
        before_digest = manifest['sha256']['data/user.sqlite3']

        # 备份完成后源继续变化，不得反向改变归档
        source.write_text('改后正文', encoding='utf-8')
        with closing(sqlite3.connect(database)) as conn:
            conn.execute("INSERT INTO answers VALUES ('B')")
            conn.commit()
        self.assertEqual(archive.read_bytes(), before_database)
        self.assertEqual(verify(archive)['sha256']['data/user.sqlite3'], before_digest)

        extract_archive(archive, self.destination)
        self.assertEqual((self.destination / expected_name).read_text(encoding='utf-8'), '正文')
        with closing(sqlite3.connect(self.destination / 'data/user.sqlite3')) as conn:
            self.assertEqual(conn.execute('SELECT value FROM answers').fetchall(), [('A',)])

    def test_snapshot_rejects_symlink_in_knowledge(self):
        knowledge = self.root / 'knowledge'
        knowledge.mkdir()
        try:
            os.symlink(self.root / 'outside.md', knowledge / 'linked.md')
        except (OSError, NotImplementedError) as exc:
            self.skipTest(f'当前环境无法创建符号链接：{exc}')
        with self.assertRaisesRegex(ValueError, '链接'):
            snapshot(self.root, self.root / 'backups')


if __name__ == '__main__':
    unittest.main()
