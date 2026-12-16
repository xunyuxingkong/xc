"""导航切换被拒绝时的回滚回归测试：标签页、active_tab 与左侧导航选中项必须一致。"""
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from scripts.catalog import ROOT
from xc.desktop import MainWindow


class NavigationRollbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        self.window = MainWindow(root, data)
        self.addCleanup(self.close_window)
        self.window.show()
        self.await_index()
        self.window.drafts.setChecked(True)

    def await_index(self):
        self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
        self.app.processEvents()
        self.assertGreater(self.window.revision, 0)

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.app.processEvents()

    def click_nav(self, index):
        self.window.nav.buttons[index].click()
        self.app.processEvents()

    def assert_navigation(self, index):
        window = self.window
        self.assertEqual(window.tabs.currentIndex(), index)
        self.assertEqual(window.tabs.currentWidget(), window.tabs.widget(index))
        self.assertEqual(window.active_tab, index)
        checked = [key for key, button in window.nav.buttons.items() if button.isChecked()]
        self.assertEqual(checked, [index])

    def locked_question(self):
        """返回一张可开考的整卷，先交卷释放一次，再把首题留在练习面板待测锁定。"""
        window = self.window
        papers = window.repo.search("paper", drafts=True)
        self.assertTrue(papers)
        paper_id = papers[0]["id"]
        session = window.exam.service.start(paper_id, drafts=True)
        identifier = window.exam.service.state(session)["questions"][0]["id"]
        window.exam.service.state(session, submit=True)
        window.open_training(identifier)
        self.assertIs(window.tabs.currentWidget(), window.practice)
        self.assertEqual(window.practice.question["id"], identifier)
        return paper_id, identifier

    def test_save_failure_rolls_back_tab_and_nav_highlight(self):
        window = self.window
        paper_id, identifier = self.locked_question()
        practice_index = window.tabs.indexOf(window.practice)
        bank_index = window.tabs.indexOf(window.question_bank)
        self.assert_navigation(practice_index)

        with patch.object(window.practice.training, "save_answer", side_effect=OSError("磁盘已满")):
            self.click_nav(bank_index)
            self.assert_navigation(practice_index)
            self.assertIn("保存失败", window.practice.status.text())
            self.assertIn("尚未保存", window.statusBar().currentMessage())

            window.set_module("verbal_reasoning")
            self.assertEqual(window.module.currentData(), window.repo.get(
                "question", identifier, drafts=True)["module"])
            self.assert_navigation(practice_index)

        self.click_nav(bank_index)
        self.assert_navigation(bank_index)

    def test_active_exam_lock_rolls_back_nav_when_clicking_practice(self):
        window = self.window
        paper_id, identifier = self.locked_question()
        practice_index = window.tabs.indexOf(window.practice)
        home_index = window.tabs.indexOf(window.home)
        self.click_nav(home_index)
        self.assert_navigation(home_index)
        self.assertEqual(window.practice.question["id"], identifier)

        session = window.exam.service.start(paper_id, drafts=True)
        self.assertTrue(window.exam.service.active_question(identifier))
        try:
            # 模考题锁定且离开前保存失败：标签页回滚，导航回到当前页。
            with patch.object(window.practice, "save", return_value=False):
                self.click_nav(practice_index)
                self.assert_navigation(home_index)
                self.assertIn("尚未交卷", window.statusBar().currentMessage())

                window.tabs.setCurrentWidget(window.practice)
                self.assert_navigation(home_index)

            # 直接打开被锁定的题：不切换页面，导航保持当前页。
            window.open_training(identifier)
            self.assert_navigation(home_index)
            self.assertIn("尚未交卷", window.statusBar().currentMessage())

            # 锁定解除后，导航与标签页同步恢复。
            window.exam.service.state(session, submit=True)
            self.click_nav(practice_index)
            self.assert_navigation(practice_index)
        finally:
            window.exam.service.state(session, submit=True)

    def test_exam_save_failure_rolls_back_tab_and_nav_highlight(self):
        window = self.window
        exam_index = window.tabs.indexOf(window.exam)
        home_index = window.tabs.indexOf(window.home)
        self.click_nav(exam_index)
        self.assert_navigation(exam_index)

        with patch.object(window.exam, "save", return_value=False):
            self.click_nav(home_index)
            self.assert_navigation(exam_index)
            self.assertIn("尚未保存", window.statusBar().currentMessage())

        self.click_nav(home_index)
        self.assert_navigation(home_index)

    def test_nav_click_and_programmatic_switch_keep_single_highlight(self):
        window = self.window
        for index in sorted(window.nav.buttons):
            self.click_nav(index)
            self.assert_navigation(index)
        window.open_knowledge("VR-LEX-01-001")
        self.assert_navigation(window.tabs.indexOf(window.workbench))
        self.assertEqual(window.knowledge.current, "VR-LEX-01-001")
        window.open_learning_view(0)
        self.assert_navigation(window.tabs.indexOf(window.workbench))


if __name__ == "__main__":
    unittest.main()
