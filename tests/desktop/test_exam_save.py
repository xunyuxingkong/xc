"""Exercise deadline and storage failures without editing the user's database."""
import unittest
import io
import tempfile
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from xc.exam_panel import ExamPanel, exam_summary
from xc.__main__ import main


class ExamSaveTests(unittest.TestCase):
    def panel(self):
        panel = SimpleNamespace(
            session='exam', question={'id': 'Q-1', 'question_type': 'calculation'},
            state={'submitted': False, 'answers': {'Q-1': 'old'}, 'remaining': 2},
            widgets=[SimpleNamespace(text=lambda: 'new')],
            service=SimpleNamespace(save=MagicMock(return_value=True), state=MagicMock()),
            summary=SimpleNamespace(setText=MagicMock()), current_index=0,
            load=MagicMock(), update_clock=MagicMock(), update_navigation=MagicMock(),
        )
        return panel

    def test_expired_answer_is_not_reported_as_saved(self):
        panel = self.panel()
        panel.service.save.return_value = False
        self.assertFalse(ExamPanel.save(panel))
        self.assertEqual(panel.state['answers']['Q-1'], 'old')
        panel.load.assert_called_once_with(0)
        self.assertIn('未保存', panel.summary.setText.call_args.args[0])

    def test_failed_save_preserves_previous_state(self):
        panel = self.panel()
        panel.service.save.side_effect = OSError('database locked')
        self.assertFalse(ExamPanel.save(panel))
        self.assertEqual(panel.state['answers']['Q-1'], 'old')
        panel.load.assert_not_called()
        self.assertIn('保存失败', panel.summary.setText.call_args.args[0])

    def test_timer_failure_is_visible_without_changing_state(self):
        panel = self.panel()
        panel.service.state.side_effect = OSError('database locked')
        ExamPanel.tick(panel)
        self.assertEqual(panel.state['remaining'], 2)
        self.assertIn('无法更新', panel.summary.setText.call_args.args[0])

    def test_review_summary_counts_unanswered_and_each_module(self):
        state = {'title': '原创模拟卷', 'questions': [
            {'id': 'Q-1', 'module': 'quantitative'}, {'id': 'Q-2', 'module': 'quantitative'},
            {'id': 'Q-3', 'module': 'verbal_reasoning'}],
            'answers': {'Q-1': 'A', 'Q-2': 'B'},
            'results': {'Q-1': {'correct': True}, 'Q-2': {'correct': False}, 'Q-3': {'correct': False}}}
        summary = exam_summary(state)
        self.assertIn('模拟正确 1/3 · 未答 1', summary)
        self.assertIn('数量关系 1/2', summary)
        self.assertIn('言语理解与表达 0/1', summary)

    def test_startup_data_failure_is_reported_without_deleting_database(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / 'knowledge').mkdir()
            (root / 'knowledge/taxonomy.yaml').write_text('test', encoding='utf-8')
            (root / 'schemas').mkdir()
            data = root / 'data'
            data.mkdir()
            database = data / 'user.sqlite3'
            database.write_bytes(b'keep')
            stderr = io.StringIO()
            with patch('sys.argv', ['xc', '--root', str(root), '--data-dir', str(data), '--smoke']), \
                 patch('xc.desktop.run', side_effect=OSError('test failure')), \
                 patch('xc.__main__.logging.basicConfig'), redirect_stderr(stderr):
                self.assertEqual(main(), 2)
            self.assertIn('保留原数据库', stderr.getvalue())
            self.assertEqual(database.read_bytes(), b'keep')


if __name__ == '__main__':
    unittest.main()
