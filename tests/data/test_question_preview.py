"""Question-bank previews omit answer and explanation fields."""
import unittest

from xc.training import public_question


class QuestionPreviewTests(unittest.TestCase):
    def test_public_preview_keeps_question_fields_but_hides_answers(self):
        question = {'id': 'Q-1', 'stem': '题干', 'options': [], 'correct_answer': ['A'],
                    'solutions': [{'content': '解析'}], 'grading': {'answers': ['1']},
                    'pitfalls': ['易错'], 'explanation_status': 'draft'}
        preview = public_question(question)
        self.assertEqual(preview, {'id': 'Q-1', 'stem': '题干', 'options': []})


if __name__ == '__main__':
    unittest.main()
