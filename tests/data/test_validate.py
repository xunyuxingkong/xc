"""在隔离副本中验证损坏数据的错误处理。"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ('scripts', 'schemas', 'knowledge', 'questions'):
            shutil.copytree(ROOT / name, self.root / name)

    def tearDown(self):
        self.temp.cleanup()

    def run_validator(self):
        env = dict(os.environ, PYTHONUTF8='1')
        return subprocess.run([sys.executable, str(self.root / 'scripts/validate.py')],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)

    def test_valid_copy(self):
        result = self.run_validator()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_missing_knowledge_field_reports_schema_error(self):
        path = next((self.root / 'knowledge/quantitative').rglob('*.md'))
        text = path.read_text(encoding='utf-8')
        text = text.replace('module: quantitative\n', '', 1)
        path.write_text(text, encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("'module' is a required property", result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_invalid_taxonomy_reports_schema_error(self):
        (self.root / 'knowledge/taxonomy.yaml').write_text('version: 1\ncategories: [null]\n', encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('taxonomy', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_question_missing_reverse_reference(self):
        path = self.root / 'questions/original/questions.jsonl'
        lines = path.read_text(encoding='utf-8').splitlines()
        question = json.loads(lines[0])
        question['id'] = 'Q-ORIGINAL-NA-999999'
        lines.append(json.dumps(question, ensure_ascii=False))
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('知识未反向引用题目', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_question_missing_options_reports_schema_error(self):
        path = self.root / 'questions/original/questions.jsonl'
        lines = path.read_text(encoding='utf-8').splitlines()
        question = json.loads(lines[0])
        del question['options']
        lines[0] = json.dumps(question, ensure_ascii=False)
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("'options' is a required property", result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_verified_node_requires_review_trail(self):
        path = self.root / 'knowledge/logical_reasoning/LR-FIG/LR-FIG-03/LR-FIG-03-006.md'
        text = path.read_text(encoding='utf-8')
        self.assertIn('status: verified\n', text)
        # 去掉审核结论但保留状态，模拟绕过审核直接改状态。
        kept = [line for line in text.split('\n') if not line.startswith('reviewer_note:')]
        path.write_text('\n'.join(kept), encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('转 verified/published 缺少 reviewer_note', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_node_question_id_must_exist(self):
        """节点不得声明题库里不存在的题目 ID。

        `question_ids` 必填但允许为空数组；真题位目前没有 question 对象，所以
        大量节点是空数组，这是合法状态。真正要拦住的是"为让字段看起来完整而
        填一个不存在的 ID"——那样节点界面会静默少一栏内容，校验却通过了。
        """
        path = self.root / 'knowledge/quantitative/AGE/AGE-01/QR-AGE-01-001.md'
        text = path.read_text(encoding='utf-8')
        self.assertIn('question_ids: []\n', text)
        text = text.replace('question_ids: []\n',
                            'question_ids:\n- Q-ORIGINAL-NA-999999\n', 1)
        path.write_text(text, encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('题目不存在 Q-ORIGINAL-NA-999999', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

    def test_invalid_redirect(self):
        (self.root / 'knowledge/redirects.yaml').write_text('redirects: [null]\n', encoding='utf-8')
        result = self.run_validator()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('每条映射必须包含字符串', result.stdout)
        self.assertNotIn('Traceback', result.stderr)

if __name__ == '__main__':
    unittest.main()
