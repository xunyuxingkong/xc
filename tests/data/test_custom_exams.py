"""Rule-generated papers preserve whole groups and deterministic ordering."""
import tempfile
import hashlib
import unittest
from pathlib import Path
from unittest.mock import patch

from xc.exams import ExamService
from xc.training import TrainingService


class FakeRepository:
    def __init__(self):
        self.questions = [dict(id=identifier, module='quantitative', difficulty=1, status='draft',
                               group_id=group, material_ids=[], question_type='single_choice',
                               correct_answer=['A'], solutions=[], source={'type': 'original'},
                               primary_node_id='NODE-1', related_node_ids=[]) for identifier, group in (
            ('Q-A', 'GROUP-1'), ('Q-B', 'GROUP-1'), ('Q-C', None), ('Q-D', None))]

    def search(self, kind, **kwargs):
        if kind != 'question':
            return []
        return [item for item in self.questions
                if kwargs.get('module') is None or item['module'] == kwargs['module']]

    def get(self, kind, identifier, **kwargs):
        if kind == 'group' and identifier == 'GROUP-1':
            return {'id': identifier, 'question_ids': ['Q-A', 'Q-B']}
        return None


class CustomExamTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.service = ExamService(TrainingService(Path(self.temp.name) / 'user.sqlite3'), FakeRepository())

    def test_group_is_not_split_and_same_seed_repeats_order(self):
        first = self.service.start_custom('quantitative', 3, 600, seed=19, drafts=True)
        second = self.service.start_custom('quantitative', 3, 600, seed=19, drafts=True)
        ids = [q['id'] for q in self.service.state(first)['questions']]
        self.assertEqual(ids, [q['id'] for q in self.service.state(second)['questions']])
        self.assertEqual(len(ids), 3)
        self.assertEqual('Q-A' in ids, 'Q-B' in ids)
        self.assertIsNone(self.service.state(first)['results'])

    def test_insufficient_questions_do_not_create_exam(self):
        with self.assertRaisesRegex(ValueError, '不足'):
            self.service.start_custom('quantitative', 5, 600, drafts=True)
        self.assertIsNone(self.service.latest())
        with self.assertRaises(ValueError):
            self.service.start_custom('quantitative', 1, 0, drafts=True)

    def test_excerpt_and_complete_paper_with_missing_slots_cannot_start_exam(self):
        paper = {'id': 'PAPER-PARTIAL', 'profile_id': 'PROFILE-1', 'completeness': 'partial',
                 'expected_slots': 2, 'sequence': ['Q-A', 'Q-B'], 'group_ids': []}
        profile = {'id': 'PROFILE-1', 'duration_seconds': 600}
        repo = self.service.repo
        repo.get = lambda kind, _identifier, **_kwargs: {'paper': paper, 'profile': profile}.get(kind)
        repo.paper_slots = lambda *_args, **_kwargs: {
            'slots': [{'slot': {'completeness': 'present'}, 'question': {'id': 'Q-A'}}]}
        with self.assertRaisesRegex(ValueError, '节选'):
            self.service.start(paper['id'], drafts=True)
        paper['completeness'] = 'complete'
        with self.assertRaisesRegex(ValueError, '不完整题位'):
            self.service.start(paper['id'], drafts=True)
        self.assertIsNone(self.service.latest())

    def test_difficulty_filter_excludes_incomplete_group(self):
        self.service.repo.questions[1]['difficulty'] = 2
        session = self.service.start_custom('quantitative', 2, 600, difficulty=1, drafts=True)
        self.assertEqual({item['id'] for item in self.service.state(session)['questions']}, {'Q-C', 'Q-D'})

    def test_exam_asset_is_frozen_and_changed_source_is_rejected(self):
        path = Path(self.temp.name) / 'image.png'
        path.write_bytes(b'original image')
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        self.service.repo.questions[2]['assets'] = ['ASSET-1']
        original_get = self.service.repo.get
        self.service.repo.get = lambda kind, identifier, **kwargs: (
            {'id': identifier, 'sha256': checksum} if kind == 'asset' else original_get(kind, identifier, **kwargs))
        self.service.repo.asset_path = lambda identifier: path
        session = self.service.start_custom('quantitative', 4, 600, drafts=True)
        path.write_bytes(b'changed image')
        self.assertEqual(self.service.asset(session, 'ASSET-1'), b'original image')
        with self.assertRaisesRegex(ValueError, '附件在读取时发生变化'):
            self.service.start_custom('quantitative', 4, 600, drafts=True)

    def test_filters_and_attempted_history_exclude_whole_group(self):
        previous = self.service.training.start(self.service.repo.questions[0])
        self.assertTrue(previous)
        session = self.service.start_custom('quantitative', 2, 600, source_type='original',
                                            node_id='NODE-1', exclude_attempted=True, drafts=True)
        self.assertEqual({item['id'] for item in self.service.state(session)['questions']}, {'Q-C', 'Q-D'})
        with self.assertRaisesRegex(ValueError, '不足'):
            self.service.start_custom('quantitative', 1, 600, node_id='MISSING', drafts=True)

    def test_multi_module_paper_preserves_order_and_module_deadlines(self):
        for identifier in ('Q-VR-A', 'Q-VR-B'):
            self.service.repo.questions.append(dict(id=identifier, module='verbal_reasoning', difficulty=1,
                                                    status='draft', group_id=None, material_ids=[],
                                                    question_type='single_choice', correct_answer=['A'],
                                                    solutions=[], source={'type': 'original'},
                                                    primary_node_id='NODE-1', related_node_ids=[]))
        sections = [
            {'module': 'quantitative', 'count': 2, 'duration_seconds': 600},
            {'module': 'verbal_reasoning', 'count': 2, 'duration_seconds': 900},
        ]
        with patch('xc.exams.time.time', return_value=5000):
            session = self.service.start_custom_multi(sections, seed=19, drafts=True)
            state = self.service.state(session)
            questions = state['questions']
            self.assertEqual([item['module'] for item in questions],
                             ['quantitative', 'quantitative', 'verbal_reasoning', 'verbal_reasoning'])
            self.assertEqual(state['active_module'], 'quantitative')
            self.assertFalse(self.service.save(session, 'Q-VR-A', ['A']))
        with patch('xc.exams.time.time', return_value=5600):
            state = self.service.state(session)
            self.assertEqual(state['active_module'], 'verbal_reasoning')
            self.assertEqual(state['section_remaining'], 900)
            self.assertTrue(self.service.save(session, 'Q-VR-A', ['A']))

    def test_multi_module_rejects_duplicate_modules_and_invalid_totals(self):
        section = {'module': 'quantitative', 'count': 1, 'duration_seconds': 600}
        with self.assertRaisesRegex(ValueError, '至少两个'):
            self.service.start_custom_multi([section], drafts=True)
        with self.assertRaisesRegex(ValueError, '不能重复'):
            self.service.start_custom_multi([section, section], drafts=True)
        with self.assertRaisesRegex(ValueError, '不超过 1440'):
            self.service.start_custom_multi([
                {'module': 'quantitative', 'count': 1, 'duration_seconds': 86400},
                {'module': 'verbal_reasoning', 'count': 1, 'duration_seconds': 60}], drafts=True)


if __name__ == '__main__':
    unittest.main()
