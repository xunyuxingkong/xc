"""Real Qt filesystem events on disposable source directories."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QCoreApplication, QEventLoop, QTimer

from xc.source_watcher import SourceWatcher
from xc.repository import Repository

ROOT = Path(__file__).resolve().parents[2]


class SourceWatcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        (self.root / 'knowledge').mkdir()
        (self.root / 'questions').mkdir()
        (self.root / 'schemas').mkdir()
        self.watcher = SourceWatcher(self.root, debounce_ms=120)
        self.addCleanup(self.watcher.deleteLater)

    def expect_change(self, action):
        loop = QEventLoop()
        observed = []

        def received():
            observed.append(True)
            loop.quit()

        self.watcher.changed.connect(received)
        timeout = QTimer()
        timeout.setSingleShot(True)
        timeout.timeout.connect(loop.quit)
        timeout.start(6000)
        action()
        loop.exec()
        self.watcher.changed.disconnect(received)
        self.assertTrue(observed, '未收到资料变更事件')

    def test_new_directory_and_file_are_watched(self):
        folder = self.root / 'knowledge' / 'new'
        note = folder / 'note.md'

        def create():
            folder.mkdir()
            note.write_text('first', encoding='utf-8')

        self.expect_change(create)
        self.assertIn(str(folder), self.watcher.watcher.directories())
        self.assertIn(str(note), self.watcher.watcher.files())
        self.expect_change(lambda: note.write_text('second', encoding='utf-8'))

    def test_private_generated_tree_is_not_watched(self):
        generated = self.root / 'knowledge' / 'private' / 'generated'
        generated.mkdir(parents=True)
        (generated / '原卷索引.md').write_text('---\nxc_generated: true\n---\n', encoding='utf-8')
        self.watcher.rearm()
        watched = set(self.watcher.watcher.directories()) | set(self.watcher.watcher.files())
        self.assertNotIn(str(generated), watched)
        self.assertNotIn(str(generated / '原卷索引.md'), watched)
        self.assertIn(str(self.root / 'knowledge'), watched)

    def test_atomic_replacement_rearms_file_watch(self):
        note = self.root / 'knowledge' / 'note.md'
        note.write_text('first', encoding='utf-8')
        self.watcher.rearm()
        replacement = self.root / 'replacement.tmp'
        replacement.write_text('replacement', encoding='utf-8')
        self.expect_change(lambda: os.replace(replacement, note))
        self.assertIn(str(note), self.watcher.watcher.files())
        self.expect_change(lambda: note.write_text('again', encoding='utf-8'))

    def test_renamed_directory_and_deleted_file_are_reconciled(self):
        folder = self.root / 'knowledge' / 'old'
        folder.mkdir()
        note = folder / 'note.md'
        note.write_text('first', encoding='utf-8')
        self.watcher.rearm()
        renamed = folder.with_name('new')
        self.expect_change(lambda: folder.rename(renamed))
        moved = renamed / note.name
        self.assertIn(str(renamed), self.watcher.watcher.directories())
        self.assertIn(str(moved), self.watcher.watcher.files())
        self.expect_change(moved.unlink)
        self.assertNotIn(str(moved), self.watcher.watcher.files())

    def test_real_change_updates_index_and_invalid_edit_preserves_last_snapshot(self):
        for name in ('knowledge', 'questions', 'schemas'):
            shutil.copytree(ROOT / name, self.root / name, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
        repo = Repository(self.root, self.root / 'index.sqlite3')
        self.assertFalse(repo.refresh().errors)
        node = repo.search('node', '语境', drafts=True)[0]
        note = self.root / node['path']
        original = note.read_text(encoding='utf-8')
        self.watcher.rearm()
        statuses = []
        self.watcher.changed.connect(lambda: statuses.append(repo.refresh()))
        self.expect_change(lambda: note.write_text(original + '\n独立同步测试标记。\n', encoding='utf-8'))
        self.assertTrue(statuses[-1].updated)
        self.assertEqual(len(repo.search('node', '独立同步测试标记', drafts=True)), 1)
        self.expect_change(lambda: note.write_text('invalid yaml\n', encoding='utf-8'))
        self.assertTrue(statuses[-1].errors)
        self.assertEqual(len(repo.search('node', '独立同步测试标记', drafts=True)), 1)

    def test_change_during_index_job_is_queued(self):
        from xc.desktop import MainWindow
        from xc.repository import IndexStatus

        window = SimpleNamespace(job=object(), refresh_pending=False, refresh_full=False, revision=1,
                                 repo=object(), statusBar=lambda: SimpleNamespace(showMessage=lambda *_: None))
        window.refresh = lambda: MainWindow.refresh(window)
        window.switch_view = MagicMock()
        window.refresh_projection_notice = MagicMock()
        MainWindow.refresh(window, full=True)
        self.assertTrue(window.refresh_pending)
        job = SimpleNamespace(signals=SimpleNamespace(result=SimpleNamespace(connect=MagicMock())))
        window.index_ready = lambda status: MainWindow.index_ready(window, status)
        with patch('xc.desktop.IndexJob', return_value=job) as factory, patch('xc.desktop.QThreadPool') as pool:
            MainWindow.index_ready(window, IndexStatus(1, False))
            factory.assert_called_once_with(window.repo, True)
            pool.globalInstance.return_value.start.assert_called_once_with(job)
        self.assertFalse(window.refresh_pending)
        window.refresh_projection_notice.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
