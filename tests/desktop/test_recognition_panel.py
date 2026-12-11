"""Exercise the real Qt tabs against a disposable knowledge and user database."""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from scripts.catalog import ROOT
from xc.desktop import MainWindow


class RecognitionPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        self.window = MainWindow(root, root / "test-data")
        self.addCleanup(self.close_window)
        self.window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
        self.app.processEvents()
        self.window.set_module("quantitative")
        self.panel = self.window.recognition_panel
        self.window.tabs.setCurrentWidget(self.panel)

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.app.processEvents()

    def test_identify_first_then_return_from_an_independent_attempt(self):
        self.panel.next_button.click()
        self.assertIn("暂无可用辨型题", self.panel.status.text())
        self.assertTrue(self.panel.solve.isHidden())
        self.window.drafts.setChecked(True)
        self.panel.next_button.click()
        self.assertTrue(self.panel.face.isVisible())
        self.assertTrue(self.panel.solve.isHidden())
        self.assertFalse(self.panel.submit_button.isEnabled())
        self.assertNotIn("参考主考点", self.panel.status.text())
        item, candidates, _ = self.panel.service.pending
        correct = next(index for index, (key, _) in enumerate(candidates) if key == item["primary_node_id"])
        self.panel.choice.setCurrentIndex(correct)
        self.panel.submit_button.click()
        self.assertIn("辨型命中", self.panel.status.text())
        self.assertIn("解题未提交", self.panel.status.text())
        self.assertIsNone(self.window.practice.attempt)

        self.panel.solve.click()
        practice = self.window.practice
        self.assertIs(self.window.tabs.currentWidget(), practice)
        self.assertEqual(practice.question["id"], item["id"])
        self.assertTrue(practice.submit_button.isEnabled())
        self.assertNotIn("参考答案", practice.stem.source)
        attempt = practice.attempt
        practice.return_recognition.click()
        self.assertIs(self.window.tabs.currentWidget(), self.panel)
        self.assertEqual(self.panel.solve.text(), "继续解题")
        self.panel.solve.click()
        self.assertEqual(practice.attempt, attempt)

    def test_open_prompt_is_cleared_if_same_question_enters_an_active_exam(self):
        self.window.drafts.setChecked(True)
        self.panel.next_button.click()
        identifier = self.panel.service.pending[0]["id"]
        self.window.tabs.setCurrentWidget(self.window.exam)
        with patch.object(self.window.exam.service, "active_question", side_effect=lambda key: key == identifier):
            self.window.tabs.setCurrentWidget(self.panel)
        self.assertTrue(self.panel.face.isHidden())
        self.assertTrue(self.panel.judgment.isHidden())
        self.assertIn("尚未交卷", self.panel.status.text())
