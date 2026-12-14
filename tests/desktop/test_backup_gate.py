"""备份启动前的保存闸门：任一保存失败都不得生成看似成功的备份。"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from xc.desktop import MainWindow


class BackupGateTests(unittest.TestCase):
    def _window(self):
        messages = []
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / 'data'
            data.mkdir()
            return SimpleNamespace(
                backup_job=None,
                repo=SimpleNamespace(root=root),
                data=data,
                practice=SimpleNamespace(save=MagicMock(return_value=True)),
                exam=SimpleNamespace(save=MagicMock(return_value=True)),
                backup_ready=lambda result: None,
                statusBar=lambda: SimpleNamespace(
                    showMessage=lambda message, timeout=0: messages.append(message)),
            ), messages

    def test_practice_save_failure_blocks_backup(self):
        window, messages = self._window()
        window.practice.save.return_value = False
        with patch('xc.desktop.QFileDialog.getExistingDirectory', return_value=str(window.data)), \
             patch('xc.desktop.BackupJob') as job, \
             patch('xc.desktop.QThreadPool.globalInstance') as pool:
            MainWindow.backup_data(window)
        job.assert_not_called()
        pool.return_value.start.assert_not_called()
        self.assertIsNone(window.backup_job)
        self.assertTrue(any('未成功保存' in message for message in messages))

    def test_exam_save_failure_blocks_backup(self):
        window, messages = self._window()
        window.exam.save.return_value = False
        with patch('xc.desktop.QFileDialog.getExistingDirectory', return_value=str(window.data)), \
             patch('xc.desktop.BackupJob') as job, \
             patch('xc.desktop.QThreadPool.globalInstance') as pool:
            MainWindow.backup_data(window)
        job.assert_not_called()
        pool.return_value.start.assert_not_called()
        self.assertTrue(any('未成功保存' in message for message in messages))

    def test_successful_saves_start_one_backup_job(self):
        window, _ = self._window()
        with patch('xc.desktop.QFileDialog.getExistingDirectory', return_value=str(window.data)), \
             patch('xc.desktop.BackupJob') as job, \
             patch('xc.desktop.QThreadPool.globalInstance') as pool:
            MainWindow.backup_data(window)
        job.assert_called_once()
        pool.return_value.start.assert_called_once_with(job.return_value)
        self.assertIs(window.backup_job, job.return_value)


if __name__ == '__main__':
    unittest.main()
