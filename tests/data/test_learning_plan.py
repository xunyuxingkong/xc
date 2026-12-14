"""Local learning plans and active-recall schedules stay in the user database."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

from scripts.catalog import MODULES
from xc.training import TrainingService


class LearningPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'user.sqlite3'
        self.service = TrainingService(self.database)

    def test_plan_defaults_are_complete_and_edits_persist(self):
        plan = self.service.learning_plan()
        self.assertEqual(set(plan['module_weights']), set(MODULES))
        self.assertEqual(sum(plan['module_weights'].values()), 100)
        saved = self.service.set_learning_plan(
            daily_questions=30, daily_minutes=90, target_date='2027-01-31',
            module_weights={'political_theory': 20, 'general_knowledge': 15,
                            'verbal_reasoning': 20, 'quantitative': 20,
                            'logical_reasoning': 15, 'data_analysis': 10})
        self.assertEqual(saved['daily_questions'], 30)
        self.assertEqual(saved['daily_minutes'], 90)
        reopened = TrainingService(self.database)
        self.assertEqual(reopened.learning_plan(), saved)

    def test_invalid_plan_does_not_change_saved_values(self):
        before = self.service.learning_plan()
        invalid = [
            dict(daily_questions=True),
            dict(daily_questions=0),
            dict(daily_minutes=1441),
            dict(target_date='tomorrow'),
            dict(module_weights={'quantitative': 100}),
            dict(module_weights={**before['module_weights'], 'quantitative': 101}),
        ]
        base = dict(daily_questions=25, daily_minutes=75, target_date=None,
                    module_weights=before['module_weights'])
        for changes in invalid:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.service.set_learning_plan(**(base | changes))
            self.assertEqual(self.service.learning_plan(), before)

    def test_active_recall_reschedules_and_keeps_history(self):
        self.service.set_review_intervals([2, 5, 9])
        self.assertEqual(self.service.memory_card_states(), {})
        self.assertEqual(self.service.review_memory_card('formula', 'QR-F-001', True), 2)
        state = self.service.memory_card_states()[('formula', 'QR-F-001')]
        self.assertEqual((state['interval_days'], state['review_count']), (2, 1))
        self.assertEqual(state['due'], (date.today() + timedelta(days=2)).isoformat())
        self.assertEqual(self.service.review_memory_card('formula', 'QR-F-001', True), 5)
        self.assertEqual(self.service.review_memory_card('formula', 'QR-F-001', False), 2)
        state = self.service.memory_card_states()[('formula', 'QR-F-001')]
        self.assertEqual((state['interval_days'], state['review_count']), (2, 3))
        with self.service._connection() as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM memory_card_events').fetchone()[0], 3)

    def test_schema_upgrade_backs_up_plan_and_card_state(self):
        self.service.set_learning_plan(daily_questions=40, daily_minutes=80, target_date=None,
                                       module_weights=self.service.learning_plan()['module_weights'])
        self.service.review_memory_card('rule', 'LR-R-001', True)
        with self.service._connection() as conn:
            conn.execute('DROP TABLE memory_card_events')
            conn.execute("UPDATE xc_schema_migrations SET version=1 WHERE component='training'")
        reopened = TrainingService(self.database)
        self.assertEqual(reopened.learning_plan()['daily_questions'], 40)
        self.assertIn(('rule', 'LR-R-001'), reopened.memory_card_states())
        backups = list((self.database.parent / 'upgrade-backups').glob('*.sqlite3'))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as backup, backup:
            self.assertEqual(backup.execute('SELECT daily_questions FROM learning_plan WHERE id=1').fetchone(), (40,))
            self.assertEqual(backup.execute('SELECT reference_id FROM memory_cards').fetchone(), ('LR-R-001',))
            self.assertIsNone(backup.execute("SELECT name FROM sqlite_master WHERE name='memory_card_events'").fetchone())


if __name__ == '__main__':
    unittest.main()
