"""D3 题集 UI：从原卷组题集、续做、提交回写、跳过与回学。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from scripts.catalog import ROOT
from xc.desktop import MainWindow
from xc.ui_common import ROLE

from tests.desktop.test_paper_browse import PAPER, SLOTS


class DrillPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        self.write("questions/paper/d3-qt.jsonl", [PAPER])
        self.write("questions/occurrence/d3-qt.jsonl", SLOTS)
        data = self.root / "test-data"
        data.mkdir()
        self.window = MainWindow(self.root, data)
        self.addCleanup(self.close_window)
        self.window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
        self.app.processEvents()
        self.window.drafts.setChecked(True)
        self.panel = self.window.drill_panel
        self.bank = self.window.question_bank

    def write(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.app.processEvents()

    def make_paper_drill(self):
        self.bank.axes.setCurrentIndex(1)
        self.app.processEvents()
        self.bank.paper_browse.reload()
        for item in self.bank.paper_browse.paper_items():
            if item.data(0, ROLE) == ('paper', 'PAPER-D2-QT-001'):
                self.bank.paper_browse.tree.setCurrentItem(item)
                self.app.processEvents()
                break
        else:
            self.fail('原卷树中未找到测试卷')
        self.bank.paper_browse.drill.click()
        self.app.processEvents()
        return self.panel.set_id

    def test_drill_tab_lives_next_to_the_question_bank(self):
        titles = [self.window.tabs.tabText(index) for index in range(self.window.tabs.count())]
        self.assertIn('题集', titles)
        self.assertLess(titles.index('题库'), titles.index('题集'))
        self.assertLess(titles.index('题集'), titles.index('专项训练'))

    def test_paper_creates_a_frozen_set_with_order_and_skips(self):
        set_id = self.make_paper_drill()
        self.assertTrue(set_id)
        state = self.window.drills.state(set_id)
        self.assertEqual(state['total'], 3)
        self.assertEqual([item['source_number'] for item in state['items']], ['1', '2', '3'])
        self.assertEqual(state['skipped'], 1)
        labels = [self.panel.items.item(index).text() for index in range(self.panel.items.count())]
        self.assertIn('缺题：来源缺页，第 2 题无法辨认', labels[1])
        self.assertIn('待做', labels[0])
        self.assertNotIn('待做', labels[1])
        self.assertTrue(self.panel.continue_button.isEnabled())

    def test_continue_opens_practice_and_the_submit_lands_in_the_set(self):
        set_id = self.make_paper_drill()
        self.panel.continue_button.click()
        self.app.processEvents()
        self.assertIs(self.window.tabs.currentWidget(), self.window.practice)
        self.assertEqual(self.window.practice.question['id'], 'Q-ORIGINAL-NA-000001')
        field = self.window.practice.inputs[0]
        field.setText('6')
        self.window.practice.save()
        self.window.practice.submit()
        self.app.processEvents()
        state = self.window.drills.state(set_id)
        self.assertEqual(state['answered'], 1)
        self.assertEqual(state['correct'], 1)
        self.assertIsNone(self.window.active_drill)
        first_attempt = state['items'][0]['attempt_id']
        self.window.tabs.setCurrentWidget(self.panel)
        self.panel.continue_button.click()
        self.assertTrue(self.window.practice.submit_button.isEnabled())
        second_attempt = self.window.practice.attempt
        self.assertNotEqual(first_attempt, second_attempt)
        self.window.practice.inputs[0].setText('6')
        self.window.tabs.setCurrentWidget(self.panel)
        self.panel.continue_button.click()
        self.assertEqual(self.window.practice.attempt, second_attempt)
        self.assertEqual(self.window.practice.inputs[0].text(), '6')
        self.window.practice.submit()
        self.assertEqual(self.window.drills.state(set_id)['answered'], 2)

    def test_skip_button_records_the_reason_and_keeps_the_set_open(self):
        set_id = self.make_paper_drill()
        self.panel.items.setCurrentRow(2)
        self.panel.skip_button.click()
        self.app.processEvents()
        state = self.window.drills.state(set_id)
        self.assertEqual(state['items'][2]['state'], 'skipped')
        self.assertIn('题集中跳过', state['items'][2]['skip_reason'])

    def test_back_to_study_opens_the_primary_node(self):
        set_id = self.make_paper_drill()
        self.panel.items.setCurrentRow(0)
        self.panel.study_button.click()
        self.app.processEvents()
        self.assertIs(self.window.tabs.currentWidget(), self.window.workbench)
        self.assertIn('QR-ENG-01-001', self.window.knowledge.current or '')

    def test_node_drill_is_created_from_the_question_bank(self):
        self.bank.axes.setCurrentIndex(0)
        self.bank.search.setText('Q-ORIGINAL-NA-000011')
        self.bank._filter_debounce.flush()
        self.app.processEvents()
        self.bank.questions.setCurrentRow(0)  # no auto-select on reload
        self.assertTrue(self.bank.drill_button.isEnabled())
        self.bank.drill_button.click()
        self.app.processEvents()
        state = self.window.drills.state(self.panel.set_id)
        self.assertEqual(state['source_kind'], 'node')
        self.assertEqual(state['source_id'], 'QR-CMB-02-001')

    def test_reopening_the_tab_keeps_the_set_list(self):
        set_id = self.make_paper_drill()
        self.panel.reload()
        self.app.processEvents()
        self.assertEqual(self.panel.sets.count(), 1)
        self.assertEqual(self.panel.set_id, set_id)


if __name__ == '__main__':
    unittest.main()
