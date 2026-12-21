"""P0-1: model-card strategy classification from the real link structure."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.catalog import ROOT
from xc.learning.model_card import card_markdown, model_card
from xc.repository import Repository
from tests.data.test_d1_fixture import strategy, strategy_link

QUESTION = "Q-ORIGINAL-NA-000008"  # VR-LEX-01-001, draft original
NODE = "VR-LEX-01-001"


def row(applicability, *, verification="verified", role="preferred", revision=1,
        strategy_id="S1", matched=("条件甲",)):
    return {"link": {"id": f"L-{strategy_id}", "question_revision": revision,
                     "strategy_id": strategy_id, "role": role,
                     "applicability": applicability, "verification": verification,
                     "matched_conditions": list(matched)},
            "strategy": {"id": strategy_id, "title": strategy_id, "conditions": ["条件甲"],
                         "steps": ["第一步"], "exclusions": [], "counterexamples": []}
            if strategy_id else None}


class FakeRepo:
    def __init__(self, rows, questions=None):
        self.rows = rows
        self.questions = questions or {
            "Q1": {"id": "Q1", "revision": 1, "status": "draft",
                   "source": {"type": "original"}, "primary_node_id": "N1",
                   "stem": "题一", "options": [], "question_type": "single_choice"},
            "Q2": {"id": "Q2", "revision": 1, "status": "draft",
                   "source": {"type": "exam"}, "primary_node_id": "N1",
                   "stem": "题二", "options": [], "question_type": "single_choice",
                   "answer_status": "disputed", "group_id": "G-MISSING"},
        }

    def get(self, kind, ident, drafts=False):
        if kind == "node" and ident == "N1":
            return {"meta": {"id": "N1", "title": "和差倍比", "module": "quantitative",
                             "question_ids": ["Q1", "Q2", "Q1"],
                             "formulas": [{"variables": [{"symbol": "S", "meaning": "两量之和"}]}],
                             "learning": {"signals": ["倍比"], "conditions": ["总量不变"]}},
                    "body": ""}
        if kind == "question":
            return self.questions.get(ident)
        return None

    def question_strategies(self, qid, drafts=False):
        return self.rows.get(qid, [])

    def links(self, ident, drafts=False):
        return ["N2"], ["N3"]

    def variations(self, **kwargs):
        return []


class ModelCardTests(unittest.TestCase):
    def test_classification_buckets_and_practice_counts(self):
        rows = {"Q1": [row("applicable"), row("inapplicable", role="rejected", strategy_id="S2"),
                       row("unverified", verification="unverified", strategy_id="S3"),
                       row("applicable", strategy_id=None),
                       row("applicable", revision=99, strategy_id="S5")],
                "Q2": []}
        card = model_card(FakeRepo(rows), "N1", drafts=True,
                          can_practice=lambda qid: qid != "Q2")
        self.assertEqual(card["strategy_counts"],
                         {"applicable": 1, "rejected": 1, "unknown": 1, "missing": 1, "stale": 1})
        self.assertEqual(card["associated_count"], 2)
        self.assertEqual(card["visible_count"], 2)
        # Q1 draft-original labelled+gradable+strategy; Q2 exam-locked,
        # disputed, missing material, unreviewed label.
        self.assertEqual(card["practice_counts"],
                         {"recognition": 1, "selection": 1, "solving": 1})
        self.assertEqual(card["practice_count"], 1)
        for reason in ("exam_locked", "missing_material", "ungradable",
                       "label_unreviewed", "no_verified_strategy"):
            self.assertEqual(card["blocked_counts"][reason], 1, reason)
        text = card_markdown(card)
        self.assertIn("已核适用 1", text)
        self.assertIn("已核拒绝 1", text)
        self.assertIn("未核 1", text)

    def test_locked_questions_do_not_enter_teaching_comparison(self):
        repo = FakeRepo({"Q1": [row("applicable")], "Q2": [row("applicable")]})
        card = model_card(repo, "N1", drafts=True, can_practice=lambda qid: qid != "Q2")
        self.assertEqual(card["visible_count"], 2)
        self.assertEqual(card["blocked_counts"]["exam_locked"], 1)
        self.assertEqual(card["strategy_counts"]["applicable"], 1)
        self.assertEqual([q["id"] for q in card["questions"]], ["Q1"])
        self.assertEqual(card["examples"], [])
        self.assertEqual(card["comparison"]["examples"], [])
        self.assertNotIn("题二", card_markdown(card))

    def test_degraded_missing_fields_show_gaps(self):
        card = model_card(FakeRepo({}), "N1", drafts=True)
        self.assertIn("第一步", card["gaps"])
        self.assertIn("缺口", card_markdown(card))
        self.assertIsNone(model_card(FakeRepo({}), "MISSING"))


class ModelCardRealRepositoryTests(unittest.TestCase):
    """Real Repository -> model card: 15 applicable / 10 rejected snapshot."""

    @classmethod
    def setUpClass(cls):
        cls._folder = tempfile.TemporaryDirectory()
        cls.root = Path(cls._folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, cls.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        links = []
        for index in range(25):
            sid = f"STR-P0-{index:02d}"
            path = cls.root / f"knowledge/learning/strategies/{sid}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(
                strategy(id=sid, title=f"策略{index}", module="verbal_reasoning",
                         node_ids=[NODE], reference_ids=[], counterexamples=[]),
                allow_unicode=True), encoding="utf-8")
            if index < 15:
                links.append(strategy_link(f"QSL-P0-{index:02d}", QUESTION, strategy_id=sid))
            else:
                links.append(strategy_link(f"QSL-P0-{index:02d}", QUESTION, strategy_id=sid,
                                           role="rejected", applicability="inapplicable",
                                           matched_conditions=[]))
        # Missing-strategy / stale-revision links are rejected by the index
        # itself; those buckets are covered by the fake-repo test above.
        path = cls.root / "knowledge/learning/strategies/STR-P0-U.yaml"
        path.write_text(yaml.safe_dump(
            strategy(id="STR-P0-U", title="未核策略", module="verbal_reasoning",
                     node_ids=[NODE], reference_ids=[], counterexamples=[]),
            allow_unicode=True), encoding="utf-8")
        links.append(strategy_link("QSL-P0-U", QUESTION, strategy_id="STR-P0-U",
                                   verification="unverified", applicability="unverified",
                                   matched_conditions=[]))
        folder = cls.root / "questions/strategy_links"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "p0.jsonl").write_text(
            "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in links),
            encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls._folder.cleanup()

    def test_real_repository_counts_reconcile(self):
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(repo.refresh().errors, ())
        card = model_card(repo, NODE, drafts=True)
        self.assertEqual(card["strategy_counts"]["applicable"], 15)
        self.assertEqual(card["strategy_counts"]["rejected"], 10)
        self.assertEqual(card["strategy_counts"]["unknown"], 1)
        self.assertEqual(card["associated_count"], 1)


if __name__ == "__main__":
    unittest.main()
