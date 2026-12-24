"""P0-02 模考锁：开考前已建立的作答/预览，交卷前不得判分或泄露标签。

复现顺序（v5.2 复核 P0-02 / 实施第一步）：先开始选法并填答案 → 开含同题的
单题自定义模考 → 切回原页直接提交、索取提示、改法、恢复、读历史反馈 →
交卷 → 重新打开续接。另测题库按题目预览的锁定回调与同题异卷别名。
"""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from random import Random

import yaml

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from scripts.catalog import ROOT
from xc.exams import ExamService
from xc.learning.method_practice import IndependentSelectionService, MethodPracticeService
from xc.repository import Repository
from xc.training import TrainingService
from tests.data.test_d1_fixture import strategy, strategy_link

CHOICE = "Q-ORIGINAL-NA-000011"    # correct C, primary QR-CMB-02-001
ALIAS = "Q-ALIAS-NA-000011"         # 同题异卷别名：不同 ID、同一 content_hash
UNRELATED = "Q-ORIGINAL-NA-000001"
NODE = "QR-CMB-02-001"
CONTENT_HASH = "a" * 64


def write_jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items),
                    encoding="utf-8")


class ExamLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls._folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, cls.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        for sid, title, step in (("STR-A", "甲法", "先列和值分布"),
                                 ("STR-B", "乙法", "先逐个枚举")):
            path = cls.root / f"knowledge/learning/strategies/{sid}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(
                strategy(id=sid, title=title, steps=[step, "第二步"],
                         counterexamples=[{"id": f"CE-{sid}", "description": "失效情形",
                                           "question_id": CHOICE}]),
                allow_unicode=True, sort_keys=False), encoding="utf-8")
        write_jsonl(cls.root / "questions/strategy_links/p0-02.jsonl", [
            strategy_link("QSL-P02-1", CHOICE, strategy_id="STR-A", role="preferred"),
            strategy_link("QSL-P02-2", CHOICE, strategy_id="STR-B", role="alternative"),
        ])
        # 同题异卷别名：原题与别名题共享 content_hash，别名难度不同以免进入组卷池。
        source = cls.root / "questions/original/learning-v3.jsonl"
        rows = [json.loads(line) for line in source.read_text(encoding="utf-8").splitlines()
                if line.strip()]
        alias = None
        for item in rows:
            if item["id"] == CHOICE:
                item["content_hash"] = CONTENT_HASH
                alias = dict(item, id=ALIAS, stem="（异卷）" + item["stem"], difficulty=3,
                             source=dict(item["source"], reference="异卷同题整理"))
        write_jsonl(source, rows)
        unverified = cls.root / "questions/unverified/questions.jsonl"
        extra = [json.loads(line) for line in unverified.read_text(encoding="utf-8").splitlines()
                 if line.strip()]
        write_jsonl(unverified, extra + [alias])
        node = cls.root / "knowledge/quantitative/CMB/CMB-02/QR-CMB-02-001.md"
        node.write_text(node.read_text(encoding="utf-8").replace(
            f"- {CHOICE}\n", f"- {CHOICE}\n- {ALIAS}\n", 1), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def setUp(self):
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(
            self.root / f"data/user-{self.id().rsplit('.', 1)[-1]}.sqlite3")
        self.exams = ExamService(self.training, self.repo)
        self.can_practice = lambda qid: not self.exams.active_question(qid)
        self.selection = IndependentSelectionService(
            self.repo, self.training, self.can_practice, rng=Random(7))
        self.method = MethodPracticeService(
            self.repo, self.training, self.can_practice, rng=Random(7))

    def start_exam_with_choice(self):
        session = self.exams.start_custom(
            "quantitative", 1, 600, difficulty=2, source_type="original",
            node_id=NODE, drafts=True)
        self.assertEqual([q["id"] for q in self.exams.state(session)["questions"]], [CHOICE])
        return session

    def selection_to_solving(self):
        view = self.selection.start(CHOICE, drafts=True)
        self.selection.confirm_presented(view["session_id"])
        sid = view["session_id"]
        row = self.selection._row(sid)
        candidates = [tuple(i) for i in json.loads(row["candidate_nodes"])]
        correct = next(i for i, (nid, _) in enumerate(candidates)
                       if nid == row["reference_node_id"])
        self.selection.submit_recognition(sid, correct, "信号", drafts=True)
        self.selection.submit_selection(sid, "STR-A", "先列分布", drafts=True)
        attempt = self.selection.begin_solve(sid, drafts=True)
        return sid, attempt

    def attempt_row(self, attempt):
        with self.training._connection() as conn:
            return dict(conn.execute("SELECT * FROM attempts WHERE id=?", (attempt,)).fetchone())

    # ---------- 核心缺陷：开始作答后开模考，切回仍可提交判分 ----------

    def test_submit_after_exam_starts_is_rejected_until_submission(self):
        sid, attempt = self.selection_to_solving()
        exam = self.start_exam_with_choice()
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.submit_answer(sid, "C", 100, drafts=True)
        # 不判分、不落提交状态，合法输入保留可续接。
        self.assertIsNone(self.attempt_row(attempt)["submitted_at"])
        row = self.selection._row(sid)
        self.assertEqual(row["stage"], "solving")
        self.assertIsNone(row["answer_correct"])
        # 交卷后按权限恢复，同一会话可续接提交。
        self.exams.state(exam, submit=True)
        review = self.selection.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["answer_correct"])

    def test_begin_solve_hint_change_and_resume_recheck_lock(self):
        sid, attempt = self.selection_to_solving()
        exam = self.start_exam_with_choice()
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.begin_solve(sid, drafts=True)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.begin_solve(sid, drafts=True, feedback_seen=True)
        self.assertFalse(self.selection._row(sid)["hinted"])  # 锁定不写提示状态
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.reveal_hint(sid, 1, drafts=True)
        self.assertEqual(self.training.hint_events(attempt), [])
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.set_actual_method(sid, "STR-B", drafts=True, reason="换法")
        self.assertEqual(self.selection._row(sid)["actual_strategy_id"], "STR-A")
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.resume(sid, drafts=True)
        self.assertIsNone(self.selection.unfinished(drafts=True))
        # 重启恢复（新服务实例读同一学习库）同样受锁。
        restarted = IndependentSelectionService(
            self.repo, self.training, self.can_practice, rng=Random(7))
        with self.assertRaisesRegex(ValueError, "模考"):
            restarted.submit_answer(sid, "C", 100, drafts=True)
        self.assertIsNone(self.attempt_row(attempt)["submitted_at"])
        self.exams.state(exam, submit=True)
        self.assertEqual(self.selection.begin_solve(sid, drafts=True), attempt)
        self.assertEqual(self.selection.resume(sid, drafts=True)["session_id"], sid)

    def test_history_feedback_reads_recheck_lock(self):
        sid, _attempt = self.selection_to_solving()
        self.assertTrue(self.selection.submit_answer(sid, "C", 100, drafts=True)["answer_correct"])
        short = self.selection.start_short(CHOICE, "first_step", drafts=True)
        self.selection.confirm_presented(short["short_id"])
        self.assertTrue(self.selection.submit_short(short["short_id"], "STR-A",
                                                    drafts=True)["correct"])
        exam = self.start_exam_with_choice()
        # 已完成会话的重复提交/复盘、阶段反馈与短练结果在交卷前均不释放。
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.submit_answer(sid, "C", 100, drafts=True)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.review(sid)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.submit_recognition(sid, 0, drafts=True)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.submit_selection(sid, "STR-A", drafts=True)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.reveal_short(short["short_id"])
        self.exams.state(exam, submit=True)
        self.assertTrue(self.selection.review(sid)["answer_correct"])
        self.assertTrue(self.selection.reveal_short(short["short_id"])["correct"])

    # ---------- 同法练习：pending 建立后开模考 ----------

    def test_method_practice_pending_hint_and_result_recheck_lock(self):
        view = self.method.next_question("STR-A", drafts=True)
        self.assertEqual(view["question"]["id"], CHOICE)
        attempt = self.method.begin("STR-A", drafts=True)
        self.method.reveal_hint(attempt, 1, drafts=True)
        exam = self.start_exam_with_choice()
        with self.assertRaisesRegex(ValueError, "模考"):
            self.method.prompt(drafts=True)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.method.reveal_hint(attempt, 2, drafts=True)
        self.assertEqual(len(self.training.hint_events(attempt)), 1)  # 不新增提示事件
        self.assertEqual(self.method.revealed_hints(attempt, drafts=True), [])
        self.assertEqual(self.method.solutions(CHOICE, drafts=True), [])
        self.assertNotIn("STR-A",
                         [s["id"] for s in self.method.strategies("quantitative", drafts=True)])
        self.assertIsNone(self.method.unfinished(drafts=True))
        # 即使作答已通过其他路径落库，交卷前也不释放解析反馈。
        self.training.save_answer(attempt, "C", 100)
        self.training.submit(attempt)
        self.assertIsNone(self.method.result(attempt, drafts=True))
        self.exams.state(exam, submit=True)
        self.assertTrue(self.method.result(attempt, drafts=True)["correct"])
        self.assertEqual([h["level"] for h in self.method.revealed_hints(attempt, drafts=True)],
                         [1])

    # ---------- 统一判断：题目身份 / 同题异卷别名 / 无关题 ----------

    def test_alias_locked_by_content_identity_and_unrelated_free(self):
        self.assertFalse(self.exams.active_question(CHOICE))
        exam = self.start_exam_with_choice()
        self.assertTrue(self.exams.active_question(CHOICE))
        self.assertTrue(self.exams.question_locked(ALIAS))
        self.assertTrue(self.exams.active_question(ALIAS))
        self.assertFalse(self.exams.question_locked(UNRELATED))
        # 无关题不被锁掉，正常练习可开始。
        view = self.selection.start(UNRELATED, drafts=True)
        self.assertEqual(view["question_id"], UNRELATED)
        with self.assertRaisesRegex(ValueError, "模考"):
            self.selection.start(ALIAS, drafts=True)
        self.exams.state(exam, submit=True)
        self.assertFalse(self.exams.question_locked(ALIAS))

    # ---------- 题库按题目预览：锁定回调与关联操作 ----------

    def test_question_bank_preview_honours_lock_callback(self):
        try:
            from PySide6.QtWidgets import QApplication

            from xc.question_bank_panel import QuestionBankPanel
        except ImportError as error:  # 无 Qt 系统库（如 libEGL）的机器上跳过，CI 会真跑
            self.skipTest(f"Qt 不可用：{error}")

        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)
        calls, opened = [], []
        def can_reveal(qid):
            calls.append(qid)
            return not self.exams.active_question(qid)
        panel = QuestionBankPanel(
            self.repo, self.training, lambda: "quantitative", lambda: True,
            lambda qid: opened.append(("training", qid)),
            open_knowledge=lambda nid: opened.append(("knowledge", nid)),
            open_drill=lambda kind, key: opened.append(("drill", kind, key)),
            can_reveal=can_reveal, papers=False)
        panel.search.setText(CHOICE)
        panel._filter_debounce.flush()
        # Step 4: no auto-select on reload; learner opens the preview.
        self.assertIsNone(panel.current_question)
        panel.questions.setCurrentRow(0)
        self.assertEqual(panel.current_question, CHOICE)
        self.assertTrue(panel.knowledge_button.isEnabled())
        self.assertTrue(panel.drill_button.isEnabled())
        self.assertIn(NODE, panel.detail.source)

        exam = self.start_exam_with_choice()
        calls.clear()
        # 预览在开考前已建立：直接点关联操作也须重查锁，不得打开目标标签/组题集。
        panel.open_selected_knowledge()
        panel.start_node_drill()
        panel.open_selected()
        self.assertIn(CHOICE, calls)
        self.assertEqual(opened, [])
        self.assertFalse(panel.knowledge_button.isEnabled())
        self.assertFalse(panel.drill_button.isEnabled())
        self.assertFalse(panel.start_training.isEnabled())
        self.assertNotIn(NODE, panel.detail.source)
        self.assertIn("模考", panel.detail.source)

        # 交卷后重新预览恢复主知识点与关联操作。
        self.exams.state(exam, submit=True)
        panel.show_question(panel.questions.currentItem())
        self.assertTrue(panel.knowledge_button.isEnabled())
        self.assertTrue(panel.drill_button.isEnabled())
        self.assertIn(NODE, panel.detail.source)
        panel.deleteLater()


if __name__ == "__main__":
    unittest.main()
