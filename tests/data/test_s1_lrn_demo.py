"""S1 联合演示完整路径验收（自编夹具，LRN-01/04~06/08~11 软件侧）。

路径：首页试点模型 → 模型卡 → 异题共同结构对照 → 独立选法（失效法被拒）
→ 换法作答 → 回查原卷题位 → 示范题排除出未见集。
真实真题/真实用户结果不在此断言，报告中标 NOT_RUN。
"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from random import Random

import yaml

from scripts.catalog import ROOT
from xc.learning.method_practice import IndependentSelectionService
from xc.learning.model_card import PILOT_NODES, model_card
from xc.learning.recognition import RecognitionService
from xc.learning.structure_comparison import structure_comparison
from xc.repository import Repository
from xc.training import TrainingService
from tests.data.test_d1_contract import occurrence, paper
from tests.data.test_d1_fixture import strategy, strategy_link
from tests.data.test_recognition_preview import exam_question
from tests.data.test_structure_comparison import CONDITIONS, NODE, FakeRepo, link, question

CHOICE = "Q-ORIGINAL-NA-000011"  # correct C


def write_jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items),
                    encoding="utf-8")


class S1LrnDemoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls._folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, cls.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        for sid, title, step in (("STR-A", "甲法", "先列和值分布"),
                                 ("STR-B", "乙法", "先逐个枚举"),
                                 ("STR-C", "丙法", "先套公式")):
            path = cls.root / f"knowledge/learning/strategies/{sid}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(
                strategy(id=sid, title=title, steps=[step, "第二步"],
                         counterexamples=[{"id": f"CE-{sid}", "description": "失效情形",
                                           "question_id": CHOICE}]),
                allow_unicode=True, sort_keys=False), encoding="utf-8")
        write_jsonl(cls.root / "questions/strategy_links/lrn-demo.jsonl", [
            strategy_link("QSL-L-1", CHOICE, strategy_id="STR-A", role="preferred"),
            strategy_link("QSL-L-2", CHOICE, strategy_id="STR-B", role="alternative"),
            strategy_link("QSL-L-3", CHOICE, strategy_id="STR-C", role="rejected",
                          applicability="inapplicable", matched_conditions=[]),
        ])
        write_jsonl(cls.root / "questions/fixture-exam.jsonl",
                    [exam_question("Q-FIXTURE-EXAM-001")])
        write_jsonl(cls.root / "questions/paper/lrn-demo.jsonl", [paper(question_ids=[CHOICE], sequence=[CHOICE], expected_slots=1, observed_slots=1, completeness="complete")])
        write_jsonl(cls.root / "questions/occurrence/lrn-demo.jsonl", [occurrence()])
        node = cls.root / "knowledge/quantitative/ENG/ENG-01/QR-ENG-01-002.md"
        node.write_text(node.read_text(encoding="utf-8").replace(
            "- Q-ORIGINAL-NA-000002\n",
            "- Q-ORIGINAL-NA-000002\n- Q-FIXTURE-EXAM-001\n"), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def setUp(self):
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())
        self.training = TrainingService(
            self.root / f"data/user-{self.id().rsplit('.', 1)[-1]}.sqlite3")
        self.locked = set()
        self.selection = IndependentSelectionService(
            self.repo, self.training, lambda qid: qid not in self.locked, rng=Random(7))

    def test_full_path_model_compare_select_switch_paper_unseen(self):
        # 首页试点 → 模型卡（LRN-09 入口、LRN-08 缺口可解释）
        self.assertTrue(PILOT_NODES)
        card = model_card(self.repo, PILOT_NODES[0], drafts=True,
                          can_practice=lambda qid: qid not in self.locked)
        self.assertIsNotNone(card)
        self.assertIn("practice_counts", card)
        self.assertIn("blocked_counts", card)

        # 异题对照解释共同结构 + 失效换法原因（LRN-09/11）
        questions = [question("Q-BUILD", "甲乙两队合作修一条路。"),
                     question("Q-PIPE", "两根进水管同时注满一池。",
                              node="QR-ENG-01-003", source="exam")]
        rows = {"Q-BUILD": [link("Q-BUILD")],
                "Q-PIPE": [link("Q-PIPE", CONDITIONS + ["注水方向相同"])]}
        comparison = structure_comparison(FakeRepo(), NODE, questions, rows, drafts=True)
        self.assertEqual(comparison["common_conditions"], sorted(CONDITIONS))
        self.assertIn("排水", "；".join(comparison["switch_reasons"]))
        # 示范题排除出未见集（未见题验证的隔离前提）
        self.assertEqual(comparison["excluded_from_unseen"], ["Q-BUILD", "Q-PIPE"])

        # 独立选法：先选失效法被拒，再换法答对（LRN-11/04）
        view = self.selection.start(CHOICE, drafts=True)
        self.selection.confirm_presented(view["session_id"])
        sid = view["session_id"]
        row = self.selection._row(sid)
        candidates = [tuple(i) for i in json.loads(row["candidate_nodes"])]
        correct = next(i for i, (nid, _) in enumerate(candidates)
                       if nid == row["reference_node_id"])
        rec = self.selection.submit_recognition(sid, correct, "信号", drafts=True,
                                                reveal=False)
        self.assertIsNone(rec["recognition_correct"])  # 选法前不泄露（LRN-04）
        sel = self.selection.submit_selection(sid, "STR-C", "先套公式", drafts=True)
        self.assertEqual(sel["selection_status"], "rejected")
        self.selection.begin_solve(sid, drafts=True, feedback_seen=True)
        self.selection.set_actual_method(sid, "STR-B", drafts=True,
                                         reason="丙法条件不成立，换枚举")
        review = self.selection.submit_answer(sid, "C", 100, drafts=True)
        self.assertTrue(review["answer_correct"])
        self.assertTrue(review["hinted"])
        self.assertEqual(review["change_reason"], "丙法条件不成立，换枚举")
        self.assertTrue(review["deviations"]["selection"])
        # 重复提交不增计（LRN-04）
        self.assertTrue(self.selection.submit_answer(sid, "A", 1, drafts=True)
                        ["answer_correct"])

        # 回查原卷：题位不变（LRN-01）
        occurrences = self.repo.question_occurrences(CHOICE, drafts=True)
        self.assertTrue(occurrences)
        paper_id = occurrences[0]["paper"]["id"]
        slots = self.repo.paper_slots(paper_id, drafts=True)
        slot_qids = [s["slot"]["question_id"] for s in slots["slots"]]
        self.assertIn(CHOICE, slot_qids)
        self.assertEqual(occurrences[0]["slot"]["source_number"], "1")

    def test_preview_and_exam_lock_isolation(self):
        # LRN-05 预览不污染正式统计；LRN-06 考试锁屏蔽
        service = RecognitionService(self.repo, self.training,
                                     lambda qid: qid not in self.locked, rng=Random(7))
        seen = False
        for _ in range(30):
            view = service.next_prompt("quantitative", drafts=True, preview=True)
            if view["preview"]:
                seen = True
                pending, candidates, _ = service.pending
                choice = next(i for i, (key, _) in enumerate(candidates)
                              if key == pending["primary_node_id"])
                result = service.submit(choice, "效率可加", module="quantitative", drafts=True, preview=True)
                self.assertTrue(result["preview"])
                self.assertFalse(result["can_solve"])
                break
            service.discard()
        self.assertTrue(seen)
        with self.training._connection() as conn:
            self.assertEqual(
                conn.execute("SELECT COUNT(*) FROM recognition_events").fetchone()[0], 0)
        self.locked = {"Q-FIXTURE-EXAM-001"}
        locked_service = RecognitionService(
            self.repo, self.training, lambda qid: qid not in self.locked, rng=Random(7))
        for _ in range(10):
            view = locked_service.next_prompt("quantitative", drafts=True, preview=True)
            self.assertFalse(view["preview"])
            locked_service.discard()

    def test_short_practice_no_attempt(self):
        # LRN-10 只练第一步后结束，无空作答
        view = self.selection.start_short(CHOICE, "first_step", drafts=True)
        self.selection.confirm_presented(view["short_id"])
        result = self.selection.submit_short(view["short_id"], "STR-A", drafts=True)
        self.assertTrue(result["correct"])
        self.assertIsNone(result["attempt_id"])
        with self.training._connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM review").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
