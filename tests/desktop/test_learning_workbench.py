import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QListWidgetItem, QPushButton

from scripts.catalog import ROOT
from xc.desktop import MainWindow
from xc.rich_text import RichText
from xc.ui_common import ROLE


class WorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name, ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        self.window = MainWindow(root, data)
        self.addCleanup(self.close_window)
        self.window.show()
        self.await_index()
        self.workbench = self.window.workbench
        self.handbook = self.window.knowledge
        self.window.set_module("quantitative")
        self.window.open_learning_view(0)

    def await_index(self):
        # Wait outside QtTest's GIL-holding waits, then deliver the queued result.
        self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
        self.app.processEvents()
        self.assertGreater(self.window.revision, 0)

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.app.processEvents()

    def test_scoped_exercises_and_reading_resume(self):
        self.window.drafts.setChecked(True)
        self.window.open_knowledge('QR-NUM-01-004')
        self.workbench.mark_reading('read')
        self.assertEqual(self.workbench.reading_status.text(), '已读')
        self.assertEqual(self.window.reading_progress.resume()['node_id'], 'QR-NUM-01-004')
        self.workbench.views.setCurrentWidget(self.workbench.exercises)
        ids = self.workbench.exercises.scope_question_ids
        self.assertEqual(ids, {q['id'] for q in self.handbook.snapshot.exercises(self.handbook.scope)})
        self.window.tabs.setCurrentWidget(self.window.home)
        self.assertTrue(self.window.home.reading_resume.isEnabled())
        self.window.home.reading_resume.click()
        self.assertEqual(self.handbook.current, 'QR-NUM-01-004')
        self.window.open_knowledge('QR-CMB-02-001')
        self.workbench.views.setCurrentWidget(self.workbench.exercises)
        with self.window.practice.training._connection() as conn:
            before = conn.execute('SELECT count(*) FROM attempts').fetchone()[0]
        self.workbench.exercises.questions.setCurrentRow(0)
        with self.window.practice.training._connection() as conn:
            self.assertEqual(conn.execute('SELECT count(*) FROM attempts').fetchone()[0], before)
        self.workbench.exercises.start_training.click()
        self.assertIs(self.window.tabs.currentWidget(), self.window.practice)
        self.assertTrue(self.window.practice.return_learning.isEnabled())
        with patch.object(self.window.practice, 'save', return_value=False):
            self.window.practice.return_learning.click()
            self.assertIs(self.window.tabs.currentWidget(), self.window.practice)
        self.window.practice.return_learning.click()
        self.assertIs(self.window.tabs.currentWidget(), self.workbench)
        self.assertEqual(self.handbook.current, 'QR-CMB-02-001')

    def test_question_bank_image_and_group_material(self):
        window = self.window
        window.drafts.setChecked(True)
        bank = window.question_bank
        window.tabs.setCurrentWidget(bank)  # hidden panels reload on entry
        bank.questions.setCurrentRow(0)  # no auto-select: open preview explicitly
        question = dict(window.repo.get('question', bank.current_question, drafts=True))
        question.update(group_id='G-TEST', material_ids=['M-TEST'],
                        options=[{'key': 'A', 'alt': '图形选项', 'asset_ids': ['PIC', 'MISSING']}])
        group = dict(id='G-TEST', title='测试题组', material_ids=['M-TEST'], question_ids=[question['id']])
        material = dict(title='共享材料', body_markdown='测试正文', assets=[])
        records = {'question': question, 'group': group, 'material': material}
        path = window.data / 'bank-test.png'
        pixels = QImage(1000, 40, QImage.Format.Format_RGB32)
        pixels.fill(0xff00ff00)
        self.assertTrue(pixels.save(str(path)))
        with patch.object(window.repo, 'get', side_effect=lambda kind, *_a, **_k: records.get(kind)):
            with patch.object(window.repo, 'asset_path', side_effect=lambda key: path if key == 'PIC' else None):
                bank.show_question(bank.questions.currentItem())
        self.assertEqual([im.width() for im in bank.detail.native.images.values()], [560])
        self.assertEqual(bank.detail.source.count('共享材料'), 1)
        self.assertIn('图片不可用（MISSING）', bank.detail.source)
        self.assertNotIn(question['solutions'][0]['content'], bank.detail.source)

    def test_active_mock_exam_blocks_practice_for_same_question(self):
        window = self.window
        window.drafts.setChecked(True)
        window.tabs.setCurrentWidget(window.question_bank)
        papers = window.repo.search('paper', drafts=True)
        session = window.exam.service.start(papers[0]['id'], drafts=True)
        state = window.exam.service.state(session)
        identifier = state['questions'][0]['id']
        self.assertIsNone(state['results'])
        window.open_training(identifier)
        self.assertIsNone(window.practice.attempt)
        self.assertIn('尚未交卷', window.statusBar().currentMessage())
        window.exam.service.state(session, submit=True)
        window.open_training(identifier)
        self.assertEqual(window.practice.question['id'], identifier)

    def test_handbook_refresh_hides_exam_locked_related_question(self):
        window = self.window
        window.drafts.setChecked(True)
        paper = window.repo.search("paper", drafts=True)[0]
        question = next(q for q in window.repo.search("question", drafts=True, limit=-1)
                        if q.get("primary_node_id") and q["id"] in paper["question_ids"])
        window.open_knowledge(question["primary_node_id"])
        self.assertTrue(any(self.handbook.links.item(i).data(ROLE) == question["id"]
                            for i in range(self.handbook.links.count())))
        window.tabs.setCurrentWidget(window.exam)
        window.exam.service.start(paper["id"], drafts=True)
        window.tabs.setCurrentWidget(window.workbench)
        self.assertFalse(any(self.handbook.links.item(i).data(ROLE) == question["id"]
                             for i in range(self.handbook.links.count())))
        self.assertIn("模考锁定", self.handbook.body.source)

    def test_chapter_scope_and_search_restore(self):
        self.assertIn("没有可读知识", self.handbook.body.source)
        self.window.drafts.setChecked(True)
        key = ("CH-QR-FOUNDATION-01", None)
        self.handbook.select_key(key)
        self.assertIn("比例与整数基础", self.handbook.heading.text())
        self.assertEqual(self.handbook.scope.chapter_id, key[0])
        self.workbench.views.setCurrentIndex(1)
        reference = self.window.reference
        self.assertEqual(reference.scope, self.handbook.scope)
        entries = [reference.listing.item(row).data(ROLE) for row in range(reference.listing.count())]
        self.assertTrue(entries)
        self.assertEqual({item["node_id"] for item in entries},
                         {"QR-NUM-01-002", "QR-NUM-01-004", "QR-RAT-01-001"})
        reference.favorite.setChecked(True)
        reference.only_favorites.setChecked(True)
        self.assertEqual(reference.listing.count(), 1)
        reference.only_favorites.setChecked(False)
        reference.open.click()
        self.assertEqual(self.handbook.scope.chapter_id, key[0])
        self.assertIs(self.workbench.views.currentWidget(), self.handbook)
        original = self.handbook.selection_key
        self.handbook.search.setText("no-match-xyz")
        self.handbook._search_debounce.flush()
        self.assertIn("没有匹配", self.handbook.body.source)
        self.handbook.search.clear()
        self.handbook._search_debounce.flush()
        self.assertEqual(self.handbook.selection_key, original)
        self.window.drafts.setChecked(False)
        self.assertIsNone(self.handbook.current)
        self.assertIn("没有可读知识", self.handbook.body.source)

    def test_deep_link_history_and_index_refresh(self):
        self.window.drafts.setChecked(True)
        self.window.open_knowledge("QR-NUM-01-004")
        self.assertTrue(self.handbook.open_anchor("变量与公式"))
        current_revision = self.window.revision
        self.window.refresh(full=True)
        self.await_index()
        self.assertGreater(self.window.revision, current_revision)
        self.assertEqual(self.handbook.current, "QR-NUM-01-004")
        self.assertIsNotNone(self.handbook.body.heading_index)
        self.window.open_knowledge("VR-LEX-01-001")
        self.assertEqual(self.handbook.current, "VR-LEX-01-001")
        self.assertIn("公式与规则说明", self.handbook.body.source)
        self.assertTrue(self.handbook.formula_card.isHidden())
        self.workbench.back.click()
        self.assertEqual(self.handbook.current, "QR-NUM-01-004")
        self.workbench.forward.click()
        self.assertEqual(self.handbook.current, "VR-LEX-01-001")

    def test_failed_training_save_blocks_view_and_module_change(self):
        self.window.drafts.setChecked(True)
        self.window.tabs.setCurrentWidget(self.window.practice)
        with patch.object(self.window.practice, "save", return_value=False):
            self.window.open_knowledge("VR-LEX-01-001")
            self.assertIs(self.window.tabs.currentWidget(), self.window.practice)
            self.window.set_module("verbal_reasoning")
            self.assertEqual(self.window.module.currentData(), "quantitative")
        self.window.open_knowledge("VR-LEX-01-001")
        self.assertIs(self.window.tabs.currentWidget(), self.workbench)
        self.assertEqual(self.handbook.current, "VR-LEX-01-001")

    def test_entry_points_from_home_bank_graph_and_history(self):
        window = self.window
        window.drafts.setChecked(True)
        window.home.weak_point_id = "VR-LEX-01-001"
        window.home.open_weak_point()
        self.assertEqual(self.handbook.current, "VR-LEX-01-001")
        window.tabs.setCurrentWidget(window.question_bank)
        window.question_bank.questions.setCurrentRow(0)
        self.assertTrue(window.question_bank.knowledge_button.isEnabled())
        window.question_bank.knowledge_button.click()
        self.assertEqual(self.handbook.current, "VR-LEX-01-001")
        window.open_knowledge("QR-NUM-01-004")
        window.open_learning_view(2)
        self.assertGreater(window.graph.neighbors.count(), 0)
        window.graph.neighbors.setCurrentRow(0)
        neighbor = window.graph.neighbors.currentItem().data(ROLE)
        self.assertTrue(neighbor)
        window.graph.follow_neighbor()
        self.assertEqual(self.handbook.current, neighbor)
        question = window.repo.get("question", "Q-ORIGINAL-NA-000008", drafts=True)
        record = QListWidgetItem()
        record.setData(ROLE, {"attempt_id": "fixture"})

        def click_history_link(dialog):
            button = next(btn for btn in dialog.findChildren(QPushButton) if btn.text() == "打开关联知识")
            button.click()
            return 1

        detail = {"question": question, "answer": None, "correct": False, "revision": 1}
        with patch.object(window.learning.training, "attempt_detail", return_value=detail):
            with patch.object(QDialog, "exec", click_history_link):
                window.learning.show_history_detail(record)
        self.assertEqual(self.handbook.current, "VR-LEX-01-001")

    def test_native_heading_navigation_ignores_code_blocks(self):
        reader = RichText()
        reader.resize(500, 180)
        reader.show()
        self.addCleanup(reader.close)
        reader.markdown("## 第一节\n\n" + ("一行正文\n\n" * 100) +
                        "~~~\n## 代码行\n~~~\n\n## 第二节\n\n" + "末段\n\n" * 25)
        self.assertEqual(reader.heading_titles, ["第一节", "第二节"])
        QTest.qWait(25)
        reader.jump_to_heading(1)
        self.assertGreater(reader.native.verticalScrollBar().value(), 0)
        reader.set_reading_zoom(130)
        self.assertEqual(reader.reading_zoom, 130)

    def test_demo_keyboard_reset_and_draft_visibility(self):
        window = self.window
        window.drafts.setChecked(True)
        window.open_knowledge("QR-CMB-02-001")
        window.open_learning_view(4)
        demo = self.workbench.demo
        self.assertEqual(demo.result.summary, "双人同和值方案数 · 19")
        slider, _, _ = demo.controls["n"]
        from PySide6.QtCore import Qt

        QTest.keyClick(slider, Qt.Key.Key_Right)
        self.assertEqual(demo.result.summary, "双人同和值方案数 · 44")
        demo.reset.click()
        self.assertEqual(demo.result.summary, "双人同和值方案数 · 19")
        window.drafts.setChecked(False)
        self.assertIsNone(demo.result)
        self.assertEqual(demo.values.count(), 0)
        self.assertFalse(demo.reset.isEnabled())

    def test_comparison_recall_and_typed_graph_share_rule(self):
        from xc.learning.comparison import comparison_columns

        window = self.window
        window.drafts.setChecked(True)
        window.open_knowledge("LR-LOG-01-001")
        window.open_learning_view(1)
        details = window.reference.listing.currentItem().data(ROLE)["record"]
        window.open_learning_view(3)
        comparison = self.workbench.comparison
        item = comparison.groups.currentData()
        columns = comparison_columns(comparison.snapshot, comparison.scope, item)
        self.assertEqual(columns[0].cells[0][2].text, details["statement"])
        window.open_learning_view(5)
        recall = self.workbench.recall
        self.assertIn("报名者", recall.card_prompt.text())
        self.assertFalse(recall.remembered_card.isEnabled())
        recall.reveal_card.click()
        self.assertIn(details["statement"], recall.card_answer.source)
        recall.remembered_card.click()
        self.assertIn(("rule", details["id"]), window.practice.training.memory_card_states())
        window.open_learning_view(2)
        self.assertTrue(any("反向前置" in window.graph.neighbors.item(i).text() for i in range(window.graph.neighbors.count())))
        window.graph.mode.setCurrentIndex(1)
        self.assertGreater(window.graph.structure.topLevelItemCount(), 0)
        self.assertFalse(recall.card_revealed)

    def test_formula_update_reaches_handbook_reference_comparison_and_recall(self):
        from xc.learning.comparison import comparison_columns

        window = self.window
        window.drafts.setChecked(True)
        window.open_knowledge("QR-ENG-01-002")
        formula = r"t=\frac{ab}{a+b}"
        replacement = r"t=\frac{ba}{a+b}"
        self.assertEqual(self.handbook.current_formula, formula)
        window.open_learning_view(5)
        recall = self.workbench.recall
        recall.reveal_card.click()
        self.assertIn(formula, recall.card_answer.source)
        note = next((window.repo.root / "knowledge").rglob("QR-ENG-01-002.md"))
        before = note.read_text(encoding="utf-8")
        self.assertIn(formula, before)
        note.write_text(before.replace(formula, replacement, 1), encoding="utf-8")
        window.refresh(full=True)
        self.await_index()
        self.assertEqual(self.handbook.current_formula, replacement)
        self.assertIn("知识已更新", recall.card_status.text())
        self.assertFalse(recall.card_revealed)
        recall.reveal_card.click()
        self.assertIn(replacement, recall.card_answer.source)
        window.open_learning_view(1)
        self.assertEqual(window.reference.listing.currentItem().data(ROLE)["record"]["latex"], replacement)
        window.open_learning_view(3)
        comparison = self.workbench.comparison
        columns = comparison_columns(comparison.snapshot, comparison.scope, comparison.groups.currentData())
        self.assertEqual(columns[1].cells[0][2].text, replacement)
