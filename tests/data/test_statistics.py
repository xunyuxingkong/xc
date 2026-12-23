"""Verify first/repeat counts, local date filtering and zero-time handling."""
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from xc.exams import ExamService
from xc.repository import canonical
from xc.training import TrainingService


class StatisticsTests(unittest.TestCase):
    def test_counts_and_local_date_filters(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = TrainingService(Path(temporary) / 'user.sqlite3')
            base = {'module': 'quantitative', 'status': 'published', 'revision': 1}
            rows = [
                dict(base, question_id='Q-2', correct=True, elapsed_ms=0, submitted_at='2026-12-11 01:00:00'),
                dict(base, question_id='Q-1', correct=True, elapsed_ms=4000, submitted_at='2026-12-11 00:30:00'),
                dict(base, question_id='Q-1', correct=False, elapsed_ms=2000, submitted_at='2026-12-10 23:30:00'),
            ]
            with patch.object(service, 'history', return_value=rows):
                totals = service.statistics()['quantitative']
                self.assertEqual((totals['first'], totals['first_correct'], totals['repeat'], totals['repeat_correct']),
                                 (2, 1, 1, 1))
                self.assertEqual((totals['elapsed_count'], totals['average_elapsed_ms']), (2, 3000))
                local_date = datetime.fromisoformat(rows[-1]['submitted_at']).replace(tzinfo=timezone.utc).astimezone().date().isoformat()
                filtered = service.statistics(from_date=local_date, to_date=local_date)['quantitative']
                expected = sum(datetime.fromisoformat(row['submitted_at']).replace(tzinfo=timezone.utc).astimezone().date().isoformat()
                               == local_date for row in rows)
                self.assertEqual(filtered['first'] + filtered['repeat'], expected)

    def test_training_filters_cover_difficulty_question_source_and_knowledge(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = TrainingService(Path(temporary) / 'user.sqlite3')
            rows = [
                dict(question_id='Q-1', module='quantitative', status='published', correct=True,
                     elapsed_ms=1000, submitted_at='2026-12-10 01:00:00', difficulty=3,
                     question_source='original', primary_node_id='QR-1'),
                dict(question_id='Q-2', module='quantitative', status='published', correct=False,
                     elapsed_ms=1500, submitted_at='2026-12-10 02:00:00', difficulty=4,
                     question_source='original', primary_node_id='QR-1'),
                dict(question_id='Q-3', module='quantitative', status='published', correct=True,
                     elapsed_ms=2000, submitted_at='2026-12-10 03:00:00', difficulty=3,
                     question_source='exam', primary_node_id='QR-2'),
            ]
            with patch.object(service, 'history', return_value=rows):
                totals = service.statistics(module='quantitative', difficulty=3,
                                            question_source='original', node_ids={'QR-1'})['quantitative']
            self.assertEqual((totals['first'], totals['first_correct'], totals['questions']), (1, 1, 1))

    def test_exam_source_is_separate_and_does_not_invent_question_time(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = TrainingService(Path(temporary) / 'user.sqlite3')
            ExamService(service, SimpleNamespace())
            question = {'id': 'Q-EXAM', 'revision': 2, 'module': 'quantitative', 'status': 'published',
                        'question_type': 'single_choice', 'correct_answer': ['A'],
                        'options': [{'key': 'A', 'text': '正确'}, {'key': 'B', 'text': '错误'}],
                        'source': {'type': 'original'}, 'difficulty': 2, 'primary_node_id': 'QR-1',
                        'solutions': []}
            submitted = int(time.time())
            with service._connection() as conn:
                conn.execute('INSERT INTO exams VALUES (?,?,?,?,?,?)',
                             ('E-1', 'P-1', canonical({'items': [question]}), submitted - 10,
                              submitted + 20, submitted))
                conn.execute('INSERT INTO exam_answers VALUES (?,?,?)', ('E-1', 'Q-EXAM', '["A"]'))
            self.assertEqual(len(service.history()), 0)
            self.assertEqual(service.exam_history()[0]['source_kind'], 'exam')
            stats = service.statistics(module='quantitative', source='exam')['quantitative']
            self.assertEqual((stats['first'], stats['first_correct'], stats['elapsed_count']), (1, 1, 0))

    def test_knowledge_statistics_require_five_samples_before_flagging_weakness(self):
        with tempfile.TemporaryDirectory() as temporary:
            service = TrainingService(Path(temporary) / 'user.sqlite3')
            rows = []
            for index in range(5):
                rows.append(dict(question_id=f'Q-A-{index}', module='quantitative', status='published',
                                 correct=index == 0, elapsed_ms=1000, submitted_at=f'2026-12-10 0{index}:00:00',
                                 primary_node_id='QR-WEAK', family_key=f'family:F{index}',
                                 hint_count=0, independent_answer=1))
            rows.append(dict(question_id='Q-NEW', module='quantitative', status='published', correct=False,
                             elapsed_ms=500, submitted_at='2026-12-10 06:00:00', primary_node_id='QR-NEW'))
            with patch.object(service, 'history', return_value=rows):
                stats = service.knowledge_statistics(module='quantitative')
            weak = next(item for item in stats if item['node_id'] == 'QR-WEAK')
            insufficient = next(item for item in stats if item['node_id'] == 'QR-NEW')
            self.assertEqual((weak['attempts'], weak['correct'], weak['accuracy']), (5, 1, 0.2))
            self.assertTrue(weak['sample_sufficient'])
            self.assertFalse(insufficient['sample_sufficient'])
