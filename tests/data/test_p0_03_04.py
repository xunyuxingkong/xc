"""P0-03/P0-04: strategy-link index identity and one applicability verdict.

P0-03: the same question/revision/strategy may carry a preferred and a
rejected relation; both must enter the derived index and be retrievable
separately, and a conclusion conflict must not silently pick the first row.
P0-04: browse / model_card / method_comparison share
``structure_comparison.classify_link`` semantics -- only a verified,
internally consistent support relation is applicable and only a verified,
consistent rejection is rejected; disputed/unverified/contradictory
relations stay unknown (never judged wrong, never recommended, and never
shown as usable in the original paper).
"""
import json
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import yaml

from scripts.catalog import ROOT
from xc.learning.browse import BrowseScope, scope_question_ids, slot_markdown
from xc.learning.method_comparison import method_comparison
from xc.learning.model_card import model_card
from xc.learning.structure_comparison import classify_link, classify_rows
from xc.repository import Repository
from tests.data.test_d1_contract import occurrence, paper, strategy, strategy_link

QUESTION = {"id": "Q1", "revision": 1, "stem": "题干", "options": []}
STRATEGY = {"id": "S1", "title": "套路甲", "conditions": ["条件甲"],
            "steps": ["第一步", "第二步"], "exclusions": ["条件变化时停用"],
            "counterexamples": [], "node_ids": ["N1"]}


def link(identifier="L1", strategy_id="S1", **overrides):
    item = {"id": identifier, "question_id": "Q1", "question_revision": 1,
            "strategy_id": strategy_id, "solution_key": None,
            "role": "preferred", "applicability": "applicable",
            "matched_conditions": ["条件甲"], "evidence": {"kind": "verified_calc"},
            "verification": "verified", "status": "draft", "revision": 1}
    item.update(overrides)
    return item


def row(item, strat=None):
    return {"link": item, "strategy": STRATEGY if strat is None else strat}


def rejected(identifier="L2", **overrides):
    base = {"role": "rejected", "applicability": "inapplicable",
            "matched_conditions": []}
    base.update(overrides)
    return link(identifier, **base)


class ClassifyLinkTests(unittest.TestCase):
    def test_verified_consistent_support_and_rejection(self):
        self.assertEqual(classify_link(link(), QUESTION, STRATEGY), "applicable")
        self.assertEqual(classify_link(link(role="alternative"), QUESTION, STRATEGY),
                         "applicable")
        self.assertEqual(classify_link(rejected(), QUESTION, STRATEGY), "rejected")

    def test_disputed_and_unverified_stay_unknown(self):
        for verification in ("disputed", "unverified"):
            self.assertEqual(
                classify_link(rejected(verification=verification), QUESTION, STRATEGY),
                "unknown", verification)
            self.assertEqual(
                classify_link(link(verification=verification), QUESTION, STRATEGY),
                "unknown", verification)

    def test_contradictory_role_and_applicability_stay_unknown(self):
        self.assertEqual(classify_link(link(applicability="inapplicable"),
                                       QUESTION, STRATEGY), "unknown")
        self.assertEqual(classify_link(rejected(applicability="applicable"),
                                       QUESTION, STRATEGY), "unknown")
        self.assertEqual(classify_link(link(applicability="unverified"),
                                       QUESTION, STRATEGY), "unknown")

    def test_stale_and_missing_strategy_are_separate(self):
        self.assertEqual(classify_link(link(question_revision=99), QUESTION, STRATEGY),
                         "stale")
        self.assertEqual(classify_link(link(), QUESTION, None), "missing")

    def test_conflicting_pair_is_unknown_in_either_order(self):
        pair = [row(link("L1")), row(rejected("L2"))]
        self.assertEqual(classify_rows(pair, QUESTION), ["unknown", "unknown"])
        self.assertEqual(classify_rows(pair[::-1], QUESTION), ["unknown", "unknown"])

    def test_same_strategy_for_different_solutions_can_coexist(self):
        pair = [row(link("L1", solution_key="SOL-A")),
                row(rejected("L2", solution_key="SOL-B"))]
        self.assertEqual(classify_rows(pair, QUESTION), ["applicable", "rejected"])


class RepositoryIndexTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        strategy_path = self.root / "knowledge/learning/strategies/STR-D1-ENG-LCM.yaml"
        strategy_path.parent.mkdir(parents=True, exist_ok=True)
        strategy_path.write_text(
            yaml.safe_dump(strategy(), allow_unicode=True, sort_keys=False),
            encoding="utf-8")
        links = [
            strategy_link(id="QSL-P0-001"),
            strategy_link(id="QSL-P0-002", role="rejected",
                          applicability="inapplicable", matched_conditions=[]),
        ]
        path = self.root / "questions/strategy_links/p0-demo.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n"
                                for item in links), encoding="utf-8")
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")

    def test_preferred_and_rejected_both_enter_index_and_round_trip(self):
        status = self.repo.refresh()
        self.assertEqual(status.errors, ())
        rows = self.repo.question_strategies("Q-ORIGINAL-NA-000001", drafts=True)
        self.assertEqual([item["link"]["id"] for item in rows],
                         ["QSL-P0-001", "QSL-P0-002"])
        self.assertEqual([item["link"]["role"] for item in rows],
                         ["preferred", "rejected"])
        by_strategy = self.repo.strategy_questions("STR-D1-ENG-LCM", drafts=True)
        self.assertEqual({item["link"]["id"] for item in by_strategy},
                         {"QSL-P0-001", "QSL-P0-002"})
        self.assertEqual(
            [item["link"]["id"] for item in self.repo.strategy_questions(
                "STR-D1-ENG-LCM", drafts=True, role="rejected")],
            ["QSL-P0-002"])
        self.assertTrue(all(item["strategy"]["id"] == "STR-D1-ENG-LCM"
                            for item in by_strategy))

    def test_old_index_schema_is_migrated_without_losing_rows(self):
        database = self.root / "data/old-index.sqlite3"
        database.parent.mkdir(parents=True, exist_ok=True)
        payload = strategy_link(id="QSL-P0-001")
        with closing(sqlite3.connect(database)) as conn, conn:
            conn.execute("""CREATE TABLE question_strategy_index (
                question_id TEXT NOT NULL, strategy_id TEXT NOT NULL,
                question_revision INTEGER NOT NULL, solution_key TEXT, role TEXT,
                applicability TEXT, verification TEXT, status TEXT,
                payload TEXT NOT NULL, PRIMARY KEY(question_id, strategy_id))""")
            conn.execute("INSERT INTO question_strategy_index VALUES (?,?,?,?,?,?,?,?,?)",
                         (payload["question_id"], payload["strategy_id"], 1, None,
                          "preferred", "applicable", "verified", "draft",
                          json.dumps(payload, ensure_ascii=False)))
        repo = Repository(self.root, database)
        rows = repo.question_strategies("Q-ORIGINAL-NA-000001", drafts=True)
        self.assertEqual([item["link"]["id"] for item in rows], ["QSL-P0-001"])
        # A refresh after migration can store the conflicting pair too.
        self.assertEqual(repo.refresh(full=True).errors, ())
        rows = repo.question_strategies("Q-ORIGINAL-NA-000001", drafts=True)
        self.assertEqual({item["link"]["id"] for item in rows},
                         {"QSL-P0-001", "QSL-P0-002"})


class BrowseVerdictTests(unittest.TestCase):
    def render(self, links):
        return slot_markdown(occurrence(), paper(), dict(QUESTION), strategies=links)

    def test_verified_applicable_and_rejected_keep_their_sections(self):
        text = self.render([row(link()), row(rejected(
            "L2", strategy_id="S2"))])
        # Second row still carries STRATEGY (title 套路甲); only section
        # placement matters here.
        self.assertIn("- **套路甲**", text)
        self.assertIn("### 反例", text)

    def test_disputed_rejection_is_not_a_counterexample(self):
        text = self.render([row(rejected(verification="disputed"))])
        self.assertNotIn("### 反例", text)
        self.assertNotIn("本例不适用", text)
        self.assertIn("争议", text)
        self.assertIn("尚未登记可用套路", text)

    def test_unverified_support_is_not_shown_as_usable(self):
        text = self.render([row(link(verification="unverified",
                                     applicability="unverified"))])
        self.assertNotIn("- **套路甲**", text)
        self.assertIn("未核", text)
        self.assertIn("尚未登记可用套路", text)

    def test_conflicting_pair_is_neither_usable_nor_counterexample(self):
        text = self.render([row(link("L1")), row(rejected("L2"))])
        self.assertNotIn("- **套路甲**", text)
        self.assertNotIn("### 反例", text)
        self.assertIn("冲突", text)

    def test_method_axis_only_follows_verified_applicable_relations(self):
        questions = {
            "Q-OK": {"id": "Q-OK", "revision": 1},
            "Q-DISPUTED": {"id": "Q-DISPUTED", "revision": 1},
            "Q-CONFLICT": {"id": "Q-CONFLICT", "revision": 1},
            "Q-STALE": {"id": "Q-STALE", "revision": 2},
        }
        rows = [
            {"link": link("L1", question_id="Q-OK"),
             "question": questions["Q-OK"], "strategy": STRATEGY},
            {"link": link("L2", question_id="Q-DISPUTED", verification="disputed"),
             "question": questions["Q-DISPUTED"], "strategy": STRATEGY},
            {"link": link("L3", question_id="Q-CONFLICT"),
             "question": questions["Q-CONFLICT"], "strategy": STRATEGY},
            {"link": rejected("L4", question_id="Q-CONFLICT"),
             "question": questions["Q-CONFLICT"], "strategy": STRATEGY},
            {"link": link("L5", question_id="Q-STALE"),
             "question": questions["Q-STALE"], "strategy": STRATEGY},
        ]

        class FakeRepo:
            def strategy_questions(self, strategy_id, drafts=False, role=None):
                return rows

        scope = BrowseScope(axis="method", strategy_id="S1", drafts=True)
        self.assertEqual(scope_question_ids(FakeRepo(), scope), ("Q-OK",))


class _CardRepo:
    def __init__(self, rows):
        self.rows = rows
        self.question = {"id": "Q1", "revision": 1, "status": "draft",
                         "source": {"type": "original"}, "primary_node_id": "N1",
                         "stem": "题一", "options": [],
                         "question_type": "single_choice"}

    def get(self, kind, ident, drafts=False):
        if kind == "node":
            return {"meta": {"id": "N1", "title": "模型", "module": "quantitative",
                             "question_ids": ["Q1"], "formulas": [],
                             "learning": {}}, "body": ""}
        return self.question if kind == "question" else None

    def question_strategies(self, qid, drafts=False):
        return self.rows

    def links(self, ident, drafts=False):
        return [], []

    def variations(self, **kwargs):
        return []


class ModelCardVerdictTests(unittest.TestCase):
    def test_conflict_and_disputed_count_as_unknown_not_rejected(self):
        rows = [row(link("L1")), row(rejected("L2")),
                row(rejected("L3", strategy_id="S2", verification="disputed"),
                    dict(STRATEGY, id="S2", title="套路乙"))]
        card = model_card(_CardRepo(rows), "N1", drafts=True)
        self.assertEqual(card["strategy_counts"]["applicable"], 0)
        self.assertEqual(card["strategy_counts"]["rejected"], 0)
        self.assertEqual(card["strategy_counts"]["unknown"], 3)
        self.assertEqual(card["practice_counts"]["selection"], 0)
        self.assertEqual(card["blocked_counts"].get("no_verified_strategy"), 1)


class _ComparisonRepo:
    def __init__(self, rows):
        self.rows = rows

    def get(self, kind, ident, drafts=False):
        return dict(QUESTION) if kind == "question" else None

    def question_strategies(self, question_id, drafts=False):
        return self.rows

    def analyses(self, question_id, drafts=False, revealed=False):
        return []


class MethodComparisonVerdictTests(unittest.TestCase):
    def test_conflicting_pair_neither_recommended_nor_rejected(self):
        card = method_comparison(
            _ComparisonRepo([row(link("L1")), row(rejected("L2"))]), "Q1", drafts=True)
        self.assertEqual(card["methods"], [])
        self.assertEqual(card["rejected"], [])
        self.assertEqual({item["link_id"] for item in card["unknown"]}, {"L1", "L2"})

    def test_disputed_rejection_stays_unknown(self):
        card = method_comparison(
            _ComparisonRepo([row(rejected(verification="disputed"))]), "Q1", drafts=True)
        self.assertEqual(card["rejected"], [])
        self.assertEqual([item["link_id"] for item in card["unknown"]], ["L2"])

    def test_same_strategy_links_are_kept_by_link_identity(self):
        rows = [row(link("L2", role="alternative", solution_key="SOL-B")),
                row(link("L1", solution_key="SOL-A"))]
        card = method_comparison(_ComparisonRepo(rows), "Q1", drafts=True)
        self.assertEqual([item["link_id"] for item in card["methods"]], ["L1", "L2"])
        self.assertEqual([item["solution_key"] for item in card["methods"]],
                         ["SOL-A", "SOL-B"])
        # Two relations of one strategy are not two comparable methods.
        self.assertFalse(card["comparable"])


if __name__ == "__main__":
    unittest.main()
