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
