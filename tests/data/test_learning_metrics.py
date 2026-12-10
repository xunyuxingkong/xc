"""Learning charts and coverage only summarize observations present in the database."""
import unittest

from xc.learning_metrics import daily_trend, knowledge_coverage


class LearningMetricsTests(unittest.TestCase):
    def test_daily_trend_reports_accuracy_and_only_measured_elapsed_time(self):
        rows = daily_trend([
            {'submitted_at': '2026-12-10 10:00:00', 'correct': True, 'elapsed_ms': 1000},
            {'submitted_at': '2026-12-10 15:00:00', 'correct': False, 'elapsed_ms': 0},
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['attempts'], rows[0]['correct'], rows[0]['accuracy']), (2, 1, 0.5))
        self.assertEqual((rows[0]['elapsed_count'], rows[0]['average_elapsed_ms']), (1, 1000))

    def test_coverage_uses_only_practiced_nodes_in_the_selected_scope(self):
        self.assertIsNone(knowledge_coverage([], {'N-1'}))
        result = knowledge_coverage({'N-1', 'N-2'}, {'N-1', 'N-outside'})
        self.assertEqual(result, {'practiced': 1, 'available': 2, 'rate': 0.5})


if __name__ == '__main__':
    unittest.main()
