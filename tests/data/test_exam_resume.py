"""模考续做与位置恢复的异常、边界与并发实际行为。

对应《Agent_A_Next_Step_Plan_20261214》§4：失效题位、交卷/过期、多场并存、
保存失败、快照损坏和多实例并发。并发用例只断言客户端真实行为（不重复、不崩、
后写生效）：决策记录 0032/0034 明确不提供多进程互斥保证，测试不得宣称互斥。
"""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from xc.exams import ExamService
from xc.training import TrainingService

START = 1000
DURATION = 600


def _question(identifier, module):
    return dict(id=identifier, module=module, difficulty=1, status='draft', group_id=None,
                material_ids=[], question_type='single_choice', correct_answer=['A'],
                solutions=[], source={'type': 'original'},
                primary_node_id='NODE-1', related_node_ids=[])


class ResumeRepository:
    """最小仓储：数量关系 4 题、言语 1 题，均无题组。"""

    def __init__(self):
        self.questions = [_question(f'Q-QUANT-{number}', 'quantitative') for number in range(1, 5)]
        self.questions.append(_question('Q-VERBAL-1', 'verbal_reasoning'))

    def search(self, kind, **kwargs):
        if kind != 'question':
            return []
        module = kwargs.get('module')
        return [item for item in self.questions if module is None or item['module'] == module]

    def get(self, kind, identifier, **kwargs):
        if kind == 'question':
            return next((item for item in self.questions if item['id'] == identifier), None)
        return None


class ExamResumeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'user.sqlite3'
        self.training = TrainingService(self.database)
        self.repo = ResumeRepository()
        self.service = ExamService(self.training, self.repo)

    def start(self, seed=19, count=3):
        return self.service.start_custom('quantitative', count, DURATION, seed=seed, drafts=True)

    def rows(self, session_id, question_id):
        with closing(sqlite3.connect(self.database)) as conn:
            return conn.execute("SELECT answer FROM exam_answers WHERE exam_id=? AND question_id=?",
                                (session_id, question_id)).fetchall()

    def test_stale_position_question_is_not_restored(self):
        """位置表指向已不在本卷的题目时，不得把它当作当前题返回。"""
        with patch('xc.exams.time.time', return_value=START):
            session = self.start()
            questions = [item['id'] for item in self.service.state(session)['questions']]
            with self.training._connection() as conn:
                conn.execute("INSERT OR REPLACE INTO exam_positions(exam_id,question_id) VALUES (?,?)",
                             (session, 'Q-DELETED'))
            state = self.service.state(session)
        self.assertIsNone(state['position'])
        self.assertEqual([item['id'] for item in state['questions']], questions)

    def test_submitted_position_is_not_restored(self):
        with patch('xc.exams.time.time', return_value=START):
            session = self.start()
            qid = self.service.state(session)['questions'][0]['id']
            self.assertTrue(self.service.remember_position(session, qid))
            self.service.state(session, submit=True)
            state = self.service.state(session)
        self.assertTrue(state['submitted'])
        self.assertIsNone(state['position'])

    def test_two_live_sessions_keep_separate_positions(self):
        with patch('xc.exams.time.time', return_value=START):
            first = self.start(seed=19)
            first_qid = self.service.state(first)['questions'][0]['id']
            second = self.start(seed=20)
            second_qid = self.service.state(second)['questions'][1]['id']
            self.assertTrue(self.service.remember_position(first, first_qid))
            self.assertTrue(self.service.remember_position(second, second_qid))
        with patch('xc.exams.time.time', return_value=START + 10):
            self.assertEqual(self.service.unfinished(), second)
            self.assertEqual(self.service.state(first)['position'], first_qid)
            self.assertEqual(self.service.state(second)['position'], second_qid)

    def test_submitting_one_session_leaves_the_other_resumable(self):
        with patch('xc.exams.time.time', return_value=START):
            first = self.start(seed=19)
            second = self.start(seed=20)
            self.service.state(second, submit=True)
        with patch('xc.exams.time.time', return_value=START + 10):
            self.assertEqual(self.service.unfinished(), first)
            self.assertTrue(self.service.state(second)['submitted'])
            self.assertFalse(self.service.state(first)['submitted'])

    def test_expired_session_rejects_position_and_keeps_answers(self):
        with patch('xc.exams.time.time', return_value=START):
            session = self.start()
            qid = self.service.state(session)['questions'][0]['id']
            self.assertTrue(self.service.save(session, qid, 'A'))
        with patch('xc.exams.time.time', return_value=START + DURATION + 1):
            self.assertIsNone(self.service.unfinished())
            self.assertFalse(self.service.remember_position(session, qid))
            state = self.service.state(session)
        self.assertTrue(state['submitted'])
        self.assertEqual(state['answers'][qid], 'A')
        self.assertEqual(len(self.rows(session, qid)), 1)

    def test_save_outside_active_section_is_rejected(self):
        """分段计时跨段后，上一模块的题不能再写答案，也不恢复它的位置。"""
        sections = [{'module': 'quantitative', 'count': 2, 'duration_seconds': 60},
                    {'module': 'verbal_reasoning', 'count': 1, 'duration_seconds': 60}]
        with patch('xc.exams.time.time', return_value=START):
            session = self.service.start_custom_multi(sections, drafts=True)
            first = self.service.state(session)['questions'][0]['id']
            self.assertTrue(self.service.save(session, first, 'A'))
            self.assertTrue(self.service.remember_position(session, first))
        with patch('xc.exams.time.time', return_value=START + 61):
            state = self.service.state(session)
            self.assertEqual(state['active_module'], 'verbal_reasoning')
            self.assertFalse(self.service.remember_position(session, first))
            self.assertFalse(self.service.save(session, first, 'B'))
            state = self.service.state(session)
        self.assertEqual(state['answers'][first], 'A')
        self.assertEqual(len(self.rows(session, first)), 1)

    def test_corrupt_snapshot_raises_clear_error_without_losing_answers(self):
        with patch('xc.exams.time.time', return_value=START):
            session = self.start()
            qid = self.service.state(session)['questions'][0]['id']
            self.assertTrue(self.service.save(session, qid, 'A'))
            with self.training._connection() as conn:
                conn.execute("UPDATE exams SET snapshot=? WHERE id=?", ('{not-json', session))
            with self.assertRaises(ValueError) as caught:
                self.service.state(session)
        self.assertIn('快照', str(caught.exception))
        self.assertEqual(len(self.rows(session, qid)), 1)

    def test_second_service_instance_resumes_same_session(self):
        """模拟两个窗口：各自实例化服务，读到同一场次与同一位置。"""
        with patch('xc.exams.time.time', return_value=START):
            session = self.start()
            qid = self.service.state(session)['questions'][2]['id']
            self.assertTrue(self.service.remember_position(session, qid))
            other = ExamService(self.training, self.repo)
            self.assertEqual(other.unfinished(), session)
            self.assertEqual(other.state(session)['position'], qid)

    def test_concurrent_saves_keep_one_row_and_last_write_wins(self):
        """无多进程互斥：同题两次写入只保留一行，后写覆盖，不产生重复或半截记录。"""
        with patch('xc.exams.time.time', return_value=START):
            session = self.start()
            qid = self.service.state(session)['questions'][0]['id']
            other = ExamService(self.training, self.repo)
            self.assertTrue(self.service.save(session, qid, 'A'))
            self.assertTrue(other.save(session, qid, 'B'))
            state = self.service.state(session)
        rows = self.rows(session, qid)
        self.assertEqual(len(rows), 1)
        self.assertEqual(json.loads(rows[0][0]), 'B')
        self.assertEqual(state['answers'][qid], 'B')


if __name__ == "__main__":
    unittest.main()
