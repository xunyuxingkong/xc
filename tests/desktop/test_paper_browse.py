"""D2 原卷轴：树、按卷阅读、缺题保留、解析折叠与预览不产生作答。"""
import base64
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QThreadPool
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QApplication

from scripts.catalog import ROOT
from scripts.export_obsidian_views import apply, build, plan
from xc.desktop import MainWindow
from xc.learning.browse import BrowseScope
from xc.repository import Repository
from xc.ui_common import ROLE

PAPER = {
    "id": "PAPER-D2-QT-001", "profile_id": "PROFILE-ORIGINAL-000001", "revision": 1,
    "group_ids": [], "question_ids": ["Q-ORIGINAL-NA-000001"],
    "sequence": ["Q-ORIGINAL-NA-000001"],
    "source_refs": [], "status": "draft", "exam_series": "national", "region_code": "CN-SC",
    "exam_year": 2024, "exam_date": None, "session_label": "副省级",
    "variant_raw": "副省级卷", "variant_normalized": "fushengji",
    "source_nature": "第三方题库整理版本", "question_number_basis": "source_order",
    "expected_slots": 3, "observed_slots": 3, "completeness": "partial",
}

SLOTS = [
    {"schema_version": 1, "id": "OCC-D2-QT-001-001", "paper_id": "PAPER-D2-QT-001",
     "slot_key": "S001", "ordinal": 1, "source_number": "1", "number_basis": "original_number",
     "module": "quantitative", "module_basis": "overview_table",
     "question_id": "Q-ORIGINAL-NA-000001", "question_revision": 1,
     "completeness": "present", "reason": None, "option_key_map": {"A": "A"},
     "answer_in_paper": ["A"], "material_ids": [], "group_id": None,
     "source_locator": {"path": "真卷.pdf", "line_start": 1}, "source_ref": None,
     "status": "draft", "revision": 1},
    {"schema_version": 1, "id": "OCC-D2-QT-001-002", "paper_id": "PAPER-D2-QT-001",
     "slot_key": "S002", "ordinal": 2, "source_number": "2", "number_basis": "unknown",
     "module": "quantitative", "module_basis": "overview_table",
     "question_id": None, "question_revision": None, "completeness": "missing",
     "reason": "来源缺页，第 2 题无法辨认", "option_key_map": None, "answer_in_paper": None,
     "material_ids": [], "group_id": None, "source_locator": None, "source_ref": None,
     "status": "draft", "revision": 1},
    {"schema_version": 1, "id": "OCC-D2-QT-001-003", "paper_id": "PAPER-D2-QT-001",
     "slot_key": "S003", "ordinal": 3, "source_number": "3", "number_basis": "original_number",
     "module": "quantitative", "module_basis": "overview_table",
     "question_id": "Q-ORIGINAL-NA-000001", "question_revision": 1,
     "completeness": "present", "reason": None, "option_key_map": {"A": "A"},
     "answer_in_paper": ["A"], "material_ids": [], "group_id": None,
     "source_locator": None, "source_ref": None, "status": "draft", "revision": 1},
]

ANALYSIS = {
    "schema_version": 1, "id": "ANA-D2-QT-001", "question_id": "Q-ORIGINAL-NA-000001",
    "question_revision": 1, "solution_key": "SOL-QT-STD", "role": "standard",
    "origin": "own_analysis",
    "layers": {"l3_standard": {"content": "取六分之一为效率，总量除以效率得 6 小时"},
               "l4_shortcut": {"content": "效率是六分之一，故总时间为六"}},
    "references": ["QR-ENG-01-001"], "evidence": {"kind": "manual_review"},
    "source_ref": None, "status": "draft", "revision": 1,
}


class PaperBrowseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.root = root
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        self.write(root, "questions/paper/d2-qt.jsonl", [PAPER])
        self.write(root, "questions/occurrence/d2-qt.jsonl", SLOTS)
        self.write(root, "questions/analyses/d2-qt.jsonl", [ANALYSIS])
        data = root / "test-data"
        data.mkdir()
        self.window = MainWindow(root, data)
        self.addCleanup(self.close_window)
        self.window.show()
        self.await_index()
        self.window.drafts.setChecked(True)
        self.bank = self.window.question_bank
        self.paper = self.bank.paper_browse

    def write(self, root, relative, items):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def await_index(self):
        self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
        self.app.processEvents()
        self.assertGreater(self.window.revision, 0)

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def open_paper(self):
        self.bank.axes.setCurrentIndex(1)
        self.app.processEvents()
        self.paper.search.clear()
        self.paper._filter_debounce.flush()
        self.paper.reload()
        for item in self.paper.paper_items():
            if item.data(0, ROLE) == ('paper', 'PAPER-D2-QT-001'):
                self.paper.tree.setCurrentItem(item)
                self.app.processEvents()
                return item
        self.fail('原卷树中未找到测试卷')

    def test_paper_axis_is_the_second_browse_axis(self):
        self.assertIsNotNone(self.paper)
        self.assertEqual(self.bank.axes.count(), 2)
        self.assertEqual(self.bank.axes.tabText(1), '按原卷')

    def test_tree_shows_exam_region_year_and_slots(self):
        item = self.open_paper()
        self.assertEqual(self.paper.current_paper, 'PAPER-D2-QT-001')
        chain = []
        parent = item.parent()
        while parent:
            chain.append(parent.text(0))
            parent = parent.parent()
        joined = ' / '.join(reversed(chain))
        self.assertIn('national', joined)
        self.assertIn('CN-SC', joined)
        self.assertIn('2024 年', joined)
        self.assertIn('副省级', joined)
        self.paper.expand_item(item)
        self.assertEqual(item.childCount(), 3)

    def test_reading_a_paper_keeps_missing_slot_in_place(self):
        self.open_paper()
        summary = self.paper.summary.text()
        self.assertIn('题位 3 个', summary)
        self.assertIn('缺题 1 个', summary)
        self.paper.show_slot(1)
        self.app.processEvents()
        self.assertIn('题位 2', self.paper.detail.source)
        self.assertIn('来源缺页，第 2 题无法辨认', self.paper.detail.source)
        self.assertIn('题序与题位仍然保留', self.paper.detail.source)
        self.assertFalse(self.paper.start_training.isEnabled())

    def test_slot_navigation_reaches_each_slot(self):
        self.open_paper()
        self.paper.show_slot(0)
        self.paper.step(1)
        self.assertEqual(self.paper.slot_index, 1)
        self.paper.step(-1)
        self.assertEqual(self.paper.slot_index, 0)
        self.assertIn('一人每小时完成', self.paper.detail.source)

    def test_preview_creates_no_attempt(self):
        def attempts():
            with self.window.practice.training._connection() as conn:
                return conn.execute('SELECT count(*) FROM attempts').fetchone()[0]
        before = attempts()
        self.open_paper()
        self.paper.show_slot(2)
        self.app.processEvents()
        self.assertEqual(attempts(), before)
        self.assertIsNone(self.window.practice.attempt)

    def test_analysis_is_collapsed_until_revealed(self):
        self.open_paper()
        self.paper.show_slot(0)
        self.app.processEvents()
        collapsed = self.paper.detail.source
        self.assertIn('默认折叠', collapsed)
        self.assertNotIn('总量除以效率得 6 小时', collapsed)
        self.paper.reveal.setChecked(True)
        self.app.processEvents()
        revealed = self.paper.detail.source
        self.assertIn('总量除以效率得 6 小时', revealed)
        self.assertIn('自研解析', revealed)

    def test_layer_selector_opens_one_layer_at_a_time(self):
        self.open_paper()
        self.paper.show_slot(0)
        self.app.processEvents()
        self.assertFalse(self.paper.layer.isEnabled())
        self.paper.reveal.setChecked(True)
        self.app.processEvents()
        self.assertTrue(self.paper.layer.isEnabled())
        self.paper.layer.setCurrentIndex(self.paper.layer.findData('l4_shortcut'))
        self.app.processEvents()
        text = self.paper.detail.source
        self.assertIn('效率是六分之一', text)
        self.assertNotIn('总量除以效率得 6 小时', text)

    def test_reading_never_shows_the_answer(self):
        self.open_paper()
        self.paper.show_slot(0)
        self.app.processEvents()
        text = self.paper.detail.source
        self.assertNotIn('正确答案', text)
        self.assertNotIn('answer_in_paper', text)
        self.assertNotIn('option_key_map', text)

    def test_active_exam_blocks_paper_analysis_until_submission(self):
        self.open_paper()
        exam = self.window.exam.service
        session = exam.start('PAPER-ORIGINAL-000001', drafts=True)
        self.assertTrue(exam.active_question('Q-ORIGINAL-NA-000001'))
        self.paper.show_slot(0)
        self.assertFalse(self.paper.reveal.isEnabled())
        self.paper.toggle_reveal(True)
        self.assertNotIn('总量除以效率得 6 小时', self.paper.detail.source)
        exam.state(session, submit=True)
        self.paper.show_slot(0)
        self.assertTrue(self.paper.reveal.isEnabled())
        self.paper.reveal.click()
        self.assertIn('总量除以效率得 6 小时', self.paper.detail.source)

    def test_projection_banner_tracks_source_content_across_two_indexes(self):
        exporter = Repository(self.root, self.root / 'test-data/export-index.sqlite3')
        self.assertFalse(exporter.refresh().errors)
        files, _ = build(exporter, axes=('paper',), drafts=True)
        target = self.root / 'knowledge/private/generated'
        apply(target, files, plan(target, files))
        self.window.refresh_projection_notice()
        self.assertTrue(self.window.projection_warning.isHidden())

        changed = dict(ANALYSIS, revision=2)
        self.write(self.root, 'questions/analyses/d2-qt.jsonl', [changed])
        self.window.refresh(full=True)
        self.await_index()
        self.assertIn('投影已过期', self.window.projection_warning.text())
        self.assertFalse(exporter.refresh().errors)
        files, _ = build(exporter, axes=('paper',), drafts=True)
        apply(target, files, plan(target, files))
        self.window.refresh_projection_notice()
        self.assertTrue(self.window.projection_warning.isHidden())

    def test_question_list_jumps_to_the_paper_slot(self):
        self.bank.axes.setCurrentIndex(0)
        self.bank.search.setText('Q-ORIGINAL-NA-000001')
        self.bank._filter_debounce.flush()
        self.app.processEvents()
        self.assertIsNone(self.bank.current_question)  # search alone opens nothing
        self.bank.questions.setCurrentRow(0)
        self.assertEqual(self.bank.current_question, 'Q-ORIGINAL-NA-000001')
        self.assertTrue(self.bank.paper_button.isEnabled())
        self.bank.paper_button.click()
        self.app.processEvents()
        self.assertIs(self.bank.axes.currentWidget(), self.paper)
        self.assertEqual(self.paper.current_paper, 'PAPER-D2-QT-001')
        self.assertEqual(self.paper.slots[self.paper.slot_index]['slot']['id'],
                         'OCC-D2-QT-001-001')

    def test_two_slots_of_one_question_are_listed_separately(self):
        self.open_paper()
        self.paper.show_slot(0)
        self.app.processEvents()
        texts = [self.paper.occurrences.item(index).text()
                 for index in range(self.paper.occurrences.count())]
        self.assertEqual(len(texts), 1)
        self.assertIn('第 3 题', texts[0])
        self.paper.follow_occurrence(self.paper.occurrences.item(0))
        self.app.processEvents()
        self.assertEqual(self.paper.slots[self.paper.slot_index]['slot']['id'],
                         'OCC-D2-QT-001-003')
        self.assertEqual(self.paper.current_paper, 'PAPER-D2-QT-001')

    def test_paper_without_slots_reports_a_real_empty_state(self):
        self.bank.axes.setCurrentIndex(1)
        self.app.processEvents()
        self.paper.reload()
        for item in self.paper.paper_items():
            if item.data(0, ROLE) == ('paper', 'PAPER-ORIGINAL-000001'):
                self.paper.tree.setCurrentItem(item)
                self.app.processEvents()
                break
        else:
            self.fail('未找到无题位的原卷')
        self.assertIn('题位 0 个', self.paper.summary.text())
        self.assertIn('尚未登记题位记录', self.paper.detail.source)
        self.assertFalse(self.paper.start_training.isEnabled())
        self.assertFalse(self.paper.next.isEnabled())

    def test_theme_toggle_keeps_the_paper_reader_working(self):
        self.open_paper()
        self.paper.show_slot(0)
        self.window.set_dark(True)
        self.app.processEvents()
        self.assertIn('题位 1', self.paper.detail.source)
        self.window.set_dark(False)
        self.app.processEvents()

    def test_scope_reports_the_open_slot(self):
        self.open_paper()
        self.paper.show_slot(2)
        scope = self.paper.scope()
        self.assertIsInstance(scope, BrowseScope)
        self.assertEqual(scope.axis, 'paper')
        self.assertEqual(scope.occurrence_id, 'OCC-D2-QT-001-003')
        self.assertTrue(scope.drafts)

    def test_keyboard_steps_through_slots(self):
        self.open_paper()
        self.paper.show_slot(0)
        shortcuts = {item.key().toString(): item
                     for item in self.paper.findChildren(QShortcut)}
        self.assertIn('Alt+Right', shortcuts)
        shortcuts['Alt+Right'].activated.emit()
        self.app.processEvents()
        self.assertEqual(self.paper.slot_index, 1)
        shortcuts['Alt+Left'].activated.emit()
        self.app.processEvents()
        self.assertEqual(self.paper.slot_index, 0)

    def test_filter_restores_every_paper_when_cleared(self):
        self.bank.axes.setCurrentIndex(1)
        self.app.processEvents()
        before = len(list(self.paper.paper_items()))
        self.paper.search.setText('不存在的卷')
        self.paper._filter_debounce.flush()
        self.app.processEvents()
        self.assertEqual([item for item in self.paper.paper_items() if not item.isHidden()], [])
        self.assertIn('命中 0 卷', self.paper.summary.text())
        self.paper.search.clear()
        self.app.processEvents()
        self.assertEqual(len([item for item in self.paper.paper_items() if not item.isHidden()]), before)

    def test_long_paper_keeps_every_slot_and_steps_to_the_end(self):
        slots = [{"schema_version": 1, "id": f"OCC-D2-LONG-{index:03d}",
                  "paper_id": "PAPER-D2-LONG-001", "slot_key": f"S{index:03d}", "ordinal": index,
                  "source_number": str(index), "number_basis": "unknown",
                  "module": "quantitative", "module_basis": "overview_table",
                  "question_id": None, "question_revision": None, "completeness": "missing",
                  "reason": "来源缺页", "option_key_map": None, "answer_in_paper": None,
                  "material_ids": [], "group_id": None, "source_locator": None,
                  "source_ref": None, "status": "draft", "revision": 1}
                 for index in range(1, 121)]
        long_paper = dict(PAPER, id="PAPER-D2-LONG-001", question_ids=[], sequence=[],
                          expected_slots=120, observed_slots=120, variant_raw="长卷")
        root = self.root
        self.write(root, "questions/paper/d2-long.jsonl", [long_paper])
        self.write(root, "questions/occurrence/d2-long.jsonl", slots)
        self.window.refresh(full=True)
        self.await_index()
        self.paper.reload()
        item = None
        for candidate in self.paper.paper_items():
            if candidate.data(0, ROLE) == ('paper', 'PAPER-D2-LONG-001'):
                item = candidate
        self.assertIsNotNone(item)
        self.paper.expand_item(item)
        self.assertEqual(item.childCount(), 120)
        self.paper.open_paper('PAPER-D2-LONG-001')
        self.assertEqual(len(self.paper.slots), 120)
        self.assertTrue(self.paper.next.isEnabled())
        self.paper.show_slot(119)
        self.assertIn('第 120 / 120 个题位', self.paper.position.text())
        self.assertFalse(self.paper.next.isEnabled())

    def test_missing_picture_is_reported_not_silently_dropped(self):
        root = self.root
        picture = root / 'questions/assets/d2-qt/dot.png'
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_bytes(base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
        digest = hashlib.sha256(picture.read_bytes()).hexdigest()
        self.write(root, 'questions/asset/d2-qt.jsonl', [{
            'id': 'ASSET-D2-QT-PIC', 'path': 'd2-qt/dot.png', 'sha256': digest,
            'media_type': 'image/png', 'alt': '图形选项'}])
        for path in (root / 'questions/original').glob('*.jsonl'):
            lines = path.read_text(encoding='utf-8').splitlines()
            for index, line in enumerate(lines):
                item = json.loads(line)
                if item.get('id') == 'Q-ORIGINAL-NA-000001':
                    item['assets'] = ['ASSET-D2-QT-PIC']
                    lines[index] = json.dumps(item, ensure_ascii=False)
            path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.window.refresh(full=True)
        self.await_index()
        self.open_paper()
        self.paper.show_slot(0)
        self.app.processEvents()
        self.assertNotIn('缺图', self.paper.detail.source)
        picture.unlink()
        self.paper.show_slot(0)
        self.app.processEvents()
        self.assertIn('缺图', self.paper.detail.source)
        self.assertIn('ASSET-D2-QT-PIC', self.paper.detail.source)
        self.assertIn('题干与选项文字照常显示', self.paper.detail.source)


if __name__ == '__main__':
    unittest.main()
