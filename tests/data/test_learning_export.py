"""History export keeps filters and leaves an existing file intact on failure."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from xc.learning_export import export_history_csv, export_records_json


class LearningExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.destination = Path(self.temp.name) / '记录.csv'
        self.training = SimpleNamespace(history=lambda: [
            {'submitted_at': '2026-12-10 01:00:00', 'question_id': 'Q-1', 'revision': 1,
             'module': 'quantitative', 'correct': True, 'elapsed_ms': 1200, 'status': 'published'},
            {'submitted_at': '2026-12-10 02:00:00', 'question_id': 'Q-2', 'revision': 2,
             'module': 'quantitative', 'correct': False, 'elapsed_ms': 3000, 'status': 'draft'},
            {'submitted_at': '2026-12-10 03:00:00', 'question_id': 'Q-3', 'revision': 1,
             'module': 'verbal_reasoning', 'correct': False, 'elapsed_ms': 1000, 'status': 'published'},
        ])

    def test_export_filters_module_and_unpublished_records(self):
        self.assertEqual(export_history_csv(self.training, self.destination, module='quantitative'), 1)
        with self.destination.open(encoding='utf-8-sig', newline='') as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][1:5], ['training', 'Q-1', '1', 'quantitative'])
        self.assertEqual(rows[1][8:10], ['正确', '1200'])
        self.assertEqual(export_history_csv(self.training, self.destination, module='quantitative', drafts=True), 2)

    def test_failed_atomic_replace_does_not_overwrite_existing_file(self):
        self.destination.write_text('existing', encoding='utf-8')
        with patch('xc.learning_export.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                export_history_csv(self.training, self.destination)
        self.assertEqual(self.destination.read_text(encoding='utf-8'), 'existing')
        self.assertEqual(list(self.destination.parent.iterdir()), [self.destination])

    def test_json_export_preserves_unicode_and_is_atomic(self):
        destination = self.destination.with_suffix('.json')
        rows = [{'question_id': 'Q-中文', 'source_kind': 'exam', 'correct': False}]
        self.assertEqual(export_records_json(rows, destination), 1)
        self.assertEqual(json.loads(destination.read_text(encoding='utf-8')), rows)
        destination.write_text('existing', encoding='utf-8')
        with patch('xc.learning_export.os.replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                export_records_json(rows, destination)
        self.assertEqual(destination.read_text(encoding='utf-8'), 'existing')
        self.assertEqual(sorted(path.name for path in destination.parent.iterdir()), ['记录.json'])


if __name__ == '__main__':
    unittest.main()
