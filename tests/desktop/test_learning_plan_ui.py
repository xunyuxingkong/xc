"""The learning page derives recall cards from the selected knowledge module."""
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from xc.desktop import ROLE
from xc.learning_panel import LearningPanel
from xc.repository import Repository
from xc.training import TrainingService


ROOT = Path(__file__).resolve().parents[2]


class LearningPlanUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_recall_cards_follow_module_visibility_and_due_state(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for name in ('knowledge', 'questions', 'schemas'):
                shutil.copytree(ROOT / name, root / name,
                                ignore=shutil.ignore_patterns('.obsidian', 'private', '.trash'))
            data = root / 'data'
            repository = Repository(root, data / 'index.sqlite3')
            self.assertFalse(repository.refresh().errors)
            training = TrainingService(data / 'user.sqlite3')
            panel = LearningPanel(SimpleNamespace(repo=repository, training=training),
                                  lambda: 'quantitative', lambda: True)
            try:
                self.assertGreater(panel.card_list.count(), 0)
                self.assertTrue(any(panel.card_list.item(i).text().startswith('公式 · ')
                                    for i in range(panel.card_list.count())))
                first = panel.card_list.item(0).data(ROLE)
                visible_count = panel.card_list.count()
                training.review_memory_card(first['kind'], first['id'], True)
                panel.reload_memory_cards()
                self.assertEqual(panel.card_list.count(), visible_count - 1)
                panel.card_due_only.setChecked(False)
                self.assertEqual(panel.card_list.count(), visible_count)
                self.assertTrue(any('下次 ' in panel.card_list.item(i).text()
                                    for i in range(panel.card_list.count())))
            finally:
                panel.close()
                panel.deleteLater()
                self.app.processEvents()


if __name__ == '__main__':
    unittest.main()
