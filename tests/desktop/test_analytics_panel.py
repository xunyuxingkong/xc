"""D3-04 学习统计视图：只展示可解释事实，样本不足显示缺数据。"""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from xc.learning_panel import LearningPanel
from xc.repository import Repository
from xc.training import TrainingService

ROOT = Path(__file__).resolve().parents[2]


class AnalyticsPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def make_panel(self, root, *, drafts):
        data = root / 'data'
        repository = Repository(root, data / 'index.sqlite3')
        self.assertFalse(repository.refresh().errors)
        training = TrainingService(data / 'user.sqlite3')
        panel = LearningPanel(SimpleNamespace(repo=repository, training=training),
                              lambda: 'quantitative', lambda: drafts)
        panel.tabs.setCurrentWidget(panel.summary_page)
        panel.refresh_analytics()
        return panel

    def test_statistics_view_shows_only_explainable_facts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            panel = self.make_panel(root, drafts=True)
            try:
                text = panel.analytics_view.toPlainText()
                self.assertIn('【考频', text)
                self.assertIn('题次', text)
                self.assertIn('独立题', text)
                self.assertIn('已登记但缺题', text)
                self.assertIn('已知未登记', text)
                self.assertIn('缺数据', text)
                self.assertIn('只计用户实际选定解法', text)
                self.assertIn('不调用 AI', text)
                for secret in ('correct_answer', 'answer_in_paper', 'option_key_map'):
                    self.assertNotIn(secret, text)
            finally:
                panel.close()
                panel.deleteLater()
                self.app.processEvents()

    def test_published_only_view_states_its_scope(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            panel = self.make_panel(root, drafts=False)
            try:
                self.assertIn('仅正式', panel.analytics_view.toPlainText())
            finally:
                panel.close()
                panel.deleteLater()
                self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
