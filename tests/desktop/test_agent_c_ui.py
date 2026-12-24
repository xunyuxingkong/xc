"""Agent C first round: home next-step states and model first-screen four."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from scripts.catalog import MODULES, ROOT
from xc.desktop import MainWindow
from xc.home_panel import HomePanel

PILOT = {"meta": {"id": "VR-SEN-02-002", "title": "横线在中间：承上启下",
                  "module": "verbal_reasoning", "status": "draft",
                  "question_ids": [], "learning": {}}}


def fake_training():
    return SimpleNamespace(
        unfinished=lambda module, drafts: [],
        review_items=lambda drafts, due_only: [],
        statistics=lambda module, drafts: {},
        knowledge_statistics=lambda module, drafts: [],
        learning_plan=lambda: {"daily_questions": 20, "daily_minutes": 60,
                               "target_date": None,
                               "module_weights": {key: 17 for key in MODULES}})


def fake_repo(visible):
    def get(kind, identifier, drafts=False):
        if kind == "node" and identifier == PILOT["meta"]["id"] and (visible or drafts):
            return PILOT
        return None
    return SimpleNamespace(get=get, links=lambda nid, drafts=False: ([], []),
                           question_strategies=lambda qid, drafts=False: [])


class HomeNextStepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def panel(self, repo, drafts):
        opened, catalog = [], []
        panel = HomePanel(fake_training(), lambda: "verbal_reasoning", lambda: drafts,
                          lambda qid: None, lambda: None, repository=repo,
                          open_knowledge=opened.append, open_catalog=lambda: catalog.append(1))
        self.addCleanup(panel.deleteLater)
        return panel, opened, catalog

    def test_draft_pilot_states_basis_and_missing_comparison(self):
        panel, opened, _ = self.panel(fake_repo(visible=True), drafts=True)
        self.assertIn("承上启下", panel.primary_note.text())
        self.assertIn("草稿预览", panel.next_basis.text())
        self.assertIn("对照题不足", panel.next_verify.text())
        panel.learn_model.click()
        self.assertEqual(opened, ["VR-SEN-02-002"])

    def test_draft_only_hidden_keeps_catalog_route_without_title(self):
        panel, opened, catalog = self.panel(fake_repo(visible=False), drafts=False)
        self.assertIn("仅有待审核草稿", panel.primary_note.text())
        self.assertNotIn("承上启下", panel.primary_note.text())
        self.assertEqual(panel.learn_model.text(), "打开知识目录")
        self.assertTrue(panel.learn_model.isEnabled())
        panel.learn_model.click()
        self.assertEqual(catalog, [1])
        self.assertEqual(opened, [])

    def test_no_material_distinguished_from_draft_only(self):
        repo = SimpleNamespace(get=lambda kind, identifier, drafts=False: None)
        panel, _, catalog = self.panel(repo, drafts=False)
        self.assertIn("暂无试点模型资料", panel.primary_note.text())
        panel.learn_model.click()
        self.assertEqual(catalog, [1])


class ModelFourTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_four_cards_on_first_screen_with_sources(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        window = MainWindow(root, data)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
        self.app.processEvents()
        window.drafts.setChecked(True)
        window.set_module("verbal_reasoning")
        window.open_knowledge("VR-SEN-02-002")
        self.app.processEvents()
        handbook = window.knowledge
        self.assertTrue(handbook.model_path.isVisible())
        self.assertTrue(handbook.four_text["recognition"].text())
        for key in ("recognition", "conditions", "shortcut", "boundary"):
            self.assertTrue(handbook.four_source[key].text(), key)
        # Four questions live in native cards, not duplicated in the body.
        self.assertNotIn("怎么认", handbook.body.heading_titles)
        handbook.body_toggle.setChecked(True)
        self.assertFalse(handbook.body.isVisible())
        handbook.body_toggle.setChecked(False)
        self.assertTrue(handbook.body.isVisible())


if __name__ == "__main__":
    unittest.main()


class TeachingAssessmentSeparationTests(unittest.TestCase):
    """Round 2: mode/stage banners and entry-control locking."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_banners_and_locks(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        window = MainWindow(root, data)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
        self.app.processEvents()
        window.drafts.setChecked(True)
        window.set_module("quantitative")

        rec = window.recognition_panel
        window.tabs.setCurrentWidget(rec)
        self.assertIn("独立测评", rec.mode_banner.text())
        rec.mode_choice.setCurrentIndex(1)
        self.assertIn("暂缓公布", rec.mode_banner.text())
        rec.mode_choice.setCurrentIndex(0)
        rec.next_button.click()
        self.app.processEvents()
        if rec.face.isVisible():  # a prompt is active: mode switches lock
            self.assertFalse(rec.mode_choice.isEnabled())
            self.assertFalse(rec.preview_toggle.isEnabled())

        method = window.method_panel
        window.tabs.setCurrentWidget(method)
        self.assertIn("教学练习", method.stage_banner.text())
        self.assertIn("独立测评", method.stage_banner.text())
        method.selection_button.click()
        self.app.processEvents()
        if method.session_stage == "recognition":
            self.assertIn("独立测评 1/4", method.stage_banner.text())
            self.assertFalse(method.selection_button.isEnabled())
            self.assertFalse(method.start_button.isEnabled())


class EmptyPoolStateTests(unittest.TestCase):
    """Round 3: unseen/empty-pool/missing states are explained, not errors."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_empty_pools_explain_and_do_not_substitute(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        window = MainWindow(root, data)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
        self.app.processEvents()
        window.set_module("quantitative")  # drafts off: pools empty

        method = window.method_panel
        window.tabs.setCurrentWidget(method)
        method.unseen_button.click()
        self.app.processEvents()
        self.assertEqual(method.empty_kind, "unseen")
        self.assertIn("未见复测 · 空池", method.stage_banner.text())
        self.assertIn("未用已见题充数", method.stage_banner.text())
        self.assertIn("查看待审核内容", method.status.text())
        self.assertTrue(method.unseen_button.isEnabled())

        method.selection_button.click()
        self.app.processEvents()
        self.assertEqual(method.empty_kind, "selection")
        self.assertIn("未降级为教学练习", method.stage_banner.text())

        rec = window.recognition_panel
        window.tabs.setCurrentWidget(rec)
        rec.next_button.click()
        self.app.processEvents()
        self.assertIn("辨型 · 空池", rec.mode_banner.text())
        self.assertIn("暂无可用辨型题", rec.status.text())


class PauseWiringTests(unittest.TestCase):
    """P0-05: pause/unavailable panel wiring and split presentation."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pause_locks_operable_and_timing_text(self):
        from xc.recognition_panel import timing_text
        self.assertIn("未知", timing_text(None))
        self.assertIn("有效 3s", timing_text(
            {"active_ms": 3000, "paused_ms": 2000, "unavailable_ms": 0,
             "timing_status": "measured"}))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        window = MainWindow(root, data)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
        self.app.processEvents()
        window.drafts.setChecked(True)
        window.set_module("quantitative")

        rec = window.recognition_panel
        window.tabs.setCurrentWidget(rec)
        rec.next_button.click()
        self.app.processEvents()
        if rec.face.isVisible():
            rec.pause_button.click()
            self.assertEqual(rec.pause_button.text(), "继续")
            self.assertFalse(rec.judgment.isEnabled())
            self.assertIn("已暂停", rec.mode_banner.text())
            rec.pause_button.click()
            self.assertTrue(rec.judgment.isEnabled())

        # Method pause wiring with a fake selection service (public tree
        # has no eligible selection question, so drive the panel directly).
        from types import SimpleNamespace as NS
        from xc.method_panel import MethodPanel
        calls = []
        fake_selection = NS(
            pause_timing=lambda sid: calls.append(("pause", sid)),
            resume_timing=lambda sid: calls.append(("resume", sid)),
            mark_unavailable=lambda sid: calls.append(("unavailable", sid)),
            mark_available=lambda sid: calls.append(("available", sid)),
            stage_timing=lambda sid: {"active_ms": 1000, "paused_ms": 0,
                                      "unavailable_ms": 0,
                                      "timing_status": "measured"})
        fake_service = NS(strategies=lambda module, drafts, **_pool: [],
                          pending_is_locked=lambda: False,
                          discard=lambda: None,
                          unfinished=lambda drafts: None)
        panel = MethodPanel(fake_service, lambda: "quantitative",
                            lambda: True, lambda node: None,
                            selection_service=fake_selection)
        self.addCleanup(panel.close)
        panel.show()
        panel.session_id = "S1"
        panel.session_stage = "recognition"
        panel.selection_row.show()
        panel.pause_button.show()
        panel.set_stage("独立测评 1/4 · 辨型")
        panel.pause_button.click()
        self.assertTrue(panel.paused)
        self.assertFalse(panel.selection_row.isEnabled())
        self.assertIn("已暂停", panel.stage_banner.text())
        panel.pause_button.click()
        self.assertFalse(panel.paused)
        self.assertTrue(panel.selection_row.isEnabled())
        self.assertIn("1/4", panel.stage_banner.text())
        self.assertEqual(calls, [("pause", "S1"), ("resume", "S1")])


class FiveQuestionsCardTests(unittest.TestCase):
    """S3: five-question cards show pending state without inventing rates."""

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_five_cards_pending_on_empty_evidence(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "schemas", "questions"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        data = root / "test-data"
        data.mkdir()
        window = MainWindow(root, data)
        self.addCleanup(window.close)
        window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(30000))
        self.app.processEvents()
        window.set_module("quantitative")
        window.tabs.setCurrentWidget(window.learning)
        window.learning.tabs.setCurrentWidget(window.learning.summary_page)
        self.app.processEvents()
        cards = window.learning.five_cards
        self.assertEqual(len(cards), 5)
        for key, (question, status, detail) in cards.items():
            self.assertTrue(question.text(), key)
            self.assertIn("待评估", status.text(), key)
            self.assertIn("样本 0/5", status.text(), key)
            self.assertIn("下一步", detail.text(), key)
        self.assertIn("可评估 0/5", window.learning.analytics_view.toPlainText())
