"""原生 Windows Qt 窗口交互：真实窗口显示、原卷树、键盘作答自动保存、模考续做。

这些用例要求 Qt 处于原生 windows 平台（不是 offscreen）。联合测试脚本在
运行前会显式设置 QT_QPA_PLATFORM=windows 并收集每个用例结果。
"""
import shutil
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit

from scripts.catalog import ROOT
from scripts.joint_integration_run import build_fixture
from xc.desktop import MainWindow
from xc.ui_common import ROLE


class NativeInteractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        if cls.app.platformName() != 'windows':
            raise unittest.SkipTest('原生交互用例必须在 windows 平台运行：' + cls.app.platformName())

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ('knowledge', 'questions', 'schemas'):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
        build_fixture(self.root)
        self.data = self.root / 'desktop-data'
        self.data.mkdir()
        self.window = self.open_window()

    def open_window(self):
        window = MainWindow(self.root, self.data)
        window.show()
        self.app.processEvents()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(20000))
        self.app.processEvents()
        self.assertGreater(window.revision, 0)
        return window

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_native_window_shows_and_renders(self):
        self.assertTrue(self.window.isVisible())
        self.assertGreaterEqual(self.window.width(), 800)
        QTest.qWait(150)
        image = self.window.grab().toImage()
        self.assertGreater(image.width(), 0)
        colors = set()
        step_x = max(1, image.width() // 48)
        step_y = max(1, image.height() // 36)
        for x in range(0, image.width(), step_x):
            for y in range(0, image.height(), step_y):
                colors.add(image.pixel(x, y))
        self.assertGreater(len(colors), 6, '原生窗口渲染为空白')

    def test_native_paper_axis_navigation(self):
        self.window.drafts.setChecked(True)
        self.window.tabs.setCurrentWidget(self.window.question_bank)
        bank = self.window.question_bank
        bank.axes.setCurrentIndex(1)
        self.app.processEvents()
        paper = bank.paper_browse
        paper.search.clear()
        paper.reload()
        self.app.processEvents()
        target = None
        for row in range(paper.tree.topLevelItemCount()):
            stack = [paper.tree.topLevelItem(row)]
            while stack:
                item = stack.pop()
                if item.data(0, ROLE) == ('paper', 'PAPER-INT-000001'):
                    target = item
                    break
                stack.extend(item.child(i) for i in range(item.childCount()))
            if target:
                break
        self.assertIsNotNone(target)
        paper.tree.setCurrentItem(target)
        self.app.processEvents()
        self.assertEqual(paper.current_paper, 'PAPER-INT-000001')
        paper.expand_item(target)
        self.app.processEvents()
        self.assertEqual(target.childCount(), 6)
        titles = [target.child(i).text(0) for i in range(target.childCount())]
        self.assertIn('101', titles[0])
        self.assertIn('106', titles[-1])
        QTest.keyClick(paper.tree, Qt.Key.Key_Down)
        QTest.qWait(80)
        paper.show_slot(3)
        self.app.processEvents()
        self.assertIn('一人每小时完成', paper.detail.source)
        with self.window.practice.training._connection() as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM attempts').fetchone()[0], 0)

    def test_native_practice_keyboard_autosave_and_resume(self):
        self.window.drafts.setChecked(True)
        self.window.tabs.setCurrentWidget(self.window.practice)
        self.window.open_training('Q-ORIGINAL-NA-000001')
        self.app.processEvents()
        practice = self.window.practice
        self.assertIsNotNone(practice.question)
        self.assertEqual(practice.question['id'], 'Q-ORIGINAL-NA-000001')
        field = practice.inputs[0]
        self.assertIsInstance(field, QLineEdit)
        QTest.keyClicks(field, '6')
        QTest.qWait(800)
        self.app.processEvents()
        attempt = practice.attempt
        self.assertEqual(practice.training.resume(attempt)['answer'], '6')
        self.close_window()
        self.window = self.open_window()
        self.window.drafts.setChecked(True)
        self.window.tabs.setCurrentWidget(self.window.practice)
        self.window.open_training('Q-ORIGINAL-NA-000001')
        self.app.processEvents()
        resumed = self.window.practice
        self.assertEqual(resumed.attempt, attempt)
        self.assertEqual(resumed.inputs[0].text(), '6')
        self.assertEqual(resumed.training.resume(attempt)['answer'], '6')

    def test_native_exam_keyboard_answer_submit_resume(self):
        self.window.drafts.setChecked(True)
        self.window.tabs.setCurrentWidget(self.window.exam)
        panel = self.window.exam
        panel.reload()
        index = panel.papers.findData('PAPER-INT-000002')
        self.assertGreaterEqual(index, 0)
        panel.papers.setCurrentIndex(index)
        QTest.mouseClick(panel.start_button, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertIsNotNone(panel.session)
        self.assertEqual([item['id'] for item in panel.state['questions']],
                         ['Q-ORIGINAL-NA-000002', 'Q-ORIGINAL-NA-000011'])
        field = panel.widgets[0]
        self.assertIsInstance(field, QLineEdit)
        QTest.keyClicks(field, '42')
        QTest.qWait(120)
        self.assertTrue(panel.save())
        panel.nav.setCurrentRow(1)
        self.app.processEvents()
        self.assertEqual(panel.question['id'], 'Q-ORIGINAL-NA-000011')
        combo = panel.widgets[0]
        combo.setCurrentIndex(2)
        self.app.processEvents()
        session = panel.session
        state = panel.service.state(session)
        self.assertEqual(state['answers'].get('Q-ORIGINAL-NA-000002'), '42')
        self.assertIn('Q-ORIGINAL-NA-000011', state['answers'])
        self.close_window()
        self.window = self.open_window()
        self.window.drafts.setChecked(True)
        self.window.tabs.setCurrentWidget(self.window.exam)
        panel = self.window.exam
        panel.reload()
        panel.resume()
        self.app.processEvents()
        self.assertEqual(panel.session, session)
        resumed = panel.service.state(session)
        self.assertEqual(resumed['answers'].get('Q-ORIGINAL-NA-000002'), '42')
        self.assertEqual(panel.question['id'], 'Q-ORIGINAL-NA-000011')
        self.assertEqual(panel.nav.currentRow(), 1)
        resumed = panel.service.state(session, submit=True)
        self.assertTrue(resumed['submitted'])
        panel.load(1)
        self.app.processEvents()
        self.assertTrue(panel.state['submitted'])
        self.assertIn('模拟正确', panel.summary.text())
        self.assertTrue(all(not widget.isEnabled() for widget in panel.widgets))
        self.assertIsNone(panel.service.unfinished())


if __name__ == '__main__':
    unittest.main()
