"""D1 合成 fixture：六模块、双卷题位、缺题、选项重排、共享材料、多解、同套路跨题型、反例与旧版混读。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import yaml

from scripts.catalog import MODULES, ROOT
from scripts.validation import ValidationService
from xc.projections import is_gradable
from xc.repository import Repository

PAPER_A = "PAPER-D1-FX-A"
PAPER_B = "PAPER-D1-FX-B"
GROUP = "GRP-ORIGINAL-000001"
MATERIAL = "MAT-ORIGINAL-000001"

# 每模块一题，凑齐六模块卷首区间。
MODULE_QUESTIONS = [
    ("political_theory", "Q-ORIGINAL-NA-000006"),
    ("general_knowledge", "Q-ORIGINAL-NA-000007"),
    ("verbal_reasoning", "Q-ORIGINAL-NA-000008"),
    ("quantitative", "Q-ORIGINAL-NA-000011"),
    ("logical_reasoning", "Q-ORIGINAL-NA-000009"),
    ("data_analysis", "Q-ORIGINAL-NA-000010"),
]
REORDERED = "Q-ORIGINAL-NA-000011"
CALCULATION = "Q-ORIGINAL-NA-000001"


def paper(identifier, question_ids, group_ids, **overrides):
    item = {
        "id": identifier, "profile_id": "PROFILE-ORIGINAL-000001", "revision": 1,
        "group_ids": group_ids, "question_ids": question_ids,
        "sequence": [*question_ids, *group_ids], "source_refs": [], "status": "draft",
        "exam_series": "provincial", "region_code": "CN-SC", "exam_year": 2024,
        "exam_date": None, "session_label": None, "variant_raw": "统考",
        "variant_normalized": "tongkao", "source_nature": "第三方题库整理版本，未认证为原卷",
        "question_number_basis": "source_order", "expected_slots": None, "observed_slots": None,
        "completeness": "partial",
    }
    item.update(overrides)
    return item


def occurrence(identifier, paper_id, ordinal, module, question_id, **overrides):
    item = {
        "schema_version": 1, "id": identifier, "paper_id": paper_id,
        "slot_key": f"S{ordinal:03d}", "ordinal": ordinal, "source_number": str(ordinal),
        "number_basis": "source_order", "module": module, "module_basis": "overview_table",
        "question_id": question_id, "question_revision": 1 if question_id else None,
        "completeness": "present" if question_id else "missing",
        "reason": None if question_id else "来源未收录本题",
        "option_key_map": None, "answer_in_paper": None, "material_ids": [], "group_id": None,
        "source_locator": {"path": "省考/四川/2024/行测-统考.md", "line_start": 100, "line_end": 120},
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def analysis(identifier, solution_key, role, **overrides):
    item = {
        "schema_version": 1, "id": identifier, "question_id": REORDERED, "question_revision": 1,
        "solution_key": solution_key, "role": role, "origin": "own_analysis",
        "layers": {"l3_standard": {"content": "按各和值的有序选取次数相乘后求和。"}},
        "references": ["F-CMB-02-001-01"], "evidence": {"kind": "manual_review"},
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def strategy(**overrides):
    item = {
        "schema_version": 1, "id": "STR-D1-FX-ENG", "module": "quantitative",
        "title": "工作总量取工期最小公倍数", "method_ids": ["M-001"],
        "node_ids": ["QR-ENG-01-001", "QR-CMB-02-001"], "reference_ids": ["F-ENG-01-001-01"],
        "conditions": ["两人或多人合作同一工作量", "各自效率恒定"],
        "exclusions": ["效率随时间变化时不适用"],
        "steps": ["取各工期最小公倍数为总量", "分别求出各自效率"],
        "counterexamples": [{"id": "CE-D1-FX-001", "description": "效率随时间变化时总量法失效",
                             "question_id": CALCULATION}],
        "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


def strategy_link(identifier, question_id, **overrides):
    item = {
        "schema_version": 1, "id": identifier, "question_id": question_id, "question_revision": 1,
        "strategy_id": "STR-D1-FX-ENG", "solution_key": None, "role": "preferred",
        "applicability": "applicable", "matched_conditions": ["同一工作量", "恒定效率"],
        "evidence": {"kind": "verified_calc"}, "verification": "verified",
        "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def variation(**overrides):
    item = {
        "schema_version": 1, "id": "VAR-D1-FX-001", "module": "quantitative",
        "title": "和值相等模型的变式与反例", "origin": "original",
        "members": [
            {"kind": "question", "id": REORDERED, "relation": "original", "note": None},
            {"kind": "question", "id": CALCULATION, "relation": "counterexample", "note": "不满足恒定效率"},
            {"kind": "node", "id": "QR-CMB-02-001", "relation": "variant", "note": None},
        ],
        "changed_conditions": ["允许重复选取"], "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


class D1FixtureTests(unittest.TestCase):
    """在隔离目录里构造一份覆盖全部 D1 场景的合成资料，并整库校验。"""

    @classmethod
    def setUpClass(cls):
        cls._temporary = tempfile.TemporaryDirectory()
        cls.root = Path(cls._temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, cls.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        cls.repo = Repository(cls.root, cls.root / "data/index.sqlite3")
        baseline = cls.repo.refresh()
        if baseline.errors:
            raise AssertionError(baseline.errors)
        cls.baseline_projection = cls.repo.learning_snapshot()[1:]
        cls.write_jsonl("questions/paper/d1-fixture.jsonl", [
            # 资料分析题由题组承载，卷不再重复列出它。
            paper(PAPER_A, [qid for _, qid in MODULE_QUESTIONS if qid != "Q-ORIGINAL-NA-000010"],
                  [GROUP], expected_slots=7, observed_slots=7),
            paper(PAPER_B, [REORDERED], [], expected_slots=1, observed_slots=1,
                  session_label="下半年", completeness="complete"),
        ])
        slots = [occurrence(f"OCC-D1-FX-A-{index:03d}", PAPER_A, index, module, qid,
                            material_ids=[MATERIAL] if qid == "Q-ORIGINAL-NA-000010" else [],
                            group_id=GROUP if qid == "Q-ORIGINAL-NA-000010" else None)
                 for index, (module, qid) in enumerate(MODULE_QUESTIONS, 1)]
        slots.append(occurrence("OCC-D1-FX-A-007", PAPER_A, 7, "quantitative", None,
                                completeness="missing", reason="来源未收录本题"))
        # 第二卷把同一逻辑题的选项顺序整体倒置。
        slots.append(occurrence("OCC-D1-FX-B-001", PAPER_B, 1, "quantitative", REORDERED,
                                option_key_map={"A": "D", "B": "C", "C": "B", "D": "A"},
                                answer_in_paper=["B"]))
        cls.write_jsonl("questions/occurrence/d1-fixture.jsonl", slots)
        cls.write_jsonl("questions/analyses/d1-fixture.jsonl", [
            analysis("ANA-D1-FX-001", "SOL-D1-FX-STD", "standard"),
            analysis("ANA-D1-FX-002", "SOL-D1-FX-FAST", "shortcut", layers={
                "l4_shortcut": {"content": "直接套用和值次数分布表。"}}),
        ])
        cls.write_jsonl("questions/strategy_links/d1-fixture.jsonl", [
            strategy_link("QSL-D1-FX-001", REORDERED),
            strategy_link("QSL-D1-FX-002", CALCULATION, role="alternative"),
        ])
        cls.write_yaml("knowledge/learning/strategies/STR-D1-FX-ENG.yaml", strategy())
        cls.write_yaml("knowledge/learning/variations/VAR-D1-FX-001.yaml", variation())
        cls.result = ValidationService(cls.root).validate()
        cls.status = cls.repo.refresh()

    @classmethod
    def tearDownClass(cls):
        cls._temporary.cleanup()

    @classmethod
    def write_jsonl(cls, relative, items):
        path = cls.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    @classmethod
    def write_yaml(cls, relative, item):
        path = cls.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")

    # ---------- 整库校验 ----------

    def test_whole_fixture_validates(self):
        self.assertEqual(self.result.errors, [])

    def test_index_accepts_the_fixture(self):
        self.assertEqual(self.status.errors, ())
        self.assertTrue(self.status.updated)

    def test_six_modules_are_covered(self):
        modules = {item["module"] for item in self.result.records["occurrence"].values()}
        self.assertEqual(modules, set(MODULES))

    # ---------- 原卷与题位 ----------

    def test_paper_a_keeps_seven_slots_including_the_missing_one(self):
        page = self.repo.paper_slots(PAPER_A, drafts=True)
        self.assertEqual(page["total"], 7)
        self.assertEqual([item["slot"]["ordinal"] for item in page["slots"]], list(range(1, 8)))
        self.assertIsNone(page["slots"][-1]["question"])
        self.assertEqual(page["slots"][-1]["slot"]["completeness"], "missing")
        self.assertEqual(page["slots"][-1]["slot"]["reason"], "来源未收录本题")

    def test_paper_a_slots_follow_the_module_overview_order(self):
        page = self.repo.paper_slots(PAPER_A, drafts=True)
        self.assertEqual([item["slot"]["module"] for item in page["slots"][:6]],
                         [module for module, _ in MODULE_QUESTIONS])

    def test_slot_counts_and_question_counts_are_separate(self):
        counts = self.repo.occurrence_counts(drafts=True)
        self.assertEqual(counts, {"slots": 8, "questions": 6, "missing_slots": 1})

    def test_reordered_paper_keeps_its_own_answer(self):
        slot = self.repo.get("occurrence", "OCC-D1-FX-B-001", drafts=True)
        self.assertEqual(slot["slot_key"], "S001")
        # 公开投影不暴露本卷答案与映射。
        self.assertNotIn("answer_in_paper", slot)
        self.assertNotIn("option_key_map", slot)
        canonical = self.repo.get("question", REORDERED, drafts=True)
        reordered = self.repo.paper_slots(PAPER_B, drafts=True)["slots"][0]["question"]
        self.assertEqual(reordered["options"][0], dict(canonical["options"][-1], key="A"))
        self.assertNotIn("correct_answer", reordered)

    def test_shared_material_slot_points_at_the_group(self):
        slot = self.repo.paper_slots(PAPER_A, drafts=True)["slots"][5]["slot"]
        self.assertEqual(slot["group_id"], GROUP)
        self.assertEqual(slot["material_ids"], [MATERIAL])

    def test_two_papers_are_distinguished_by_session(self):
        papers = {item["id"]: item for item in self.repo.search("paper", drafts=True)}
        self.assertEqual(papers[PAPER_A]["session_label"], None)
        self.assertEqual(papers[PAPER_B]["session_label"], "下半年")

    def test_slot_questions_deduplicate_across_papers(self):
        questions = self.repo.paper_slot_questions(PAPER_A, drafts=True)
        self.assertEqual(len(questions), 6)
        self.assertEqual(len({item["id"] for item in questions}), 6)

    # ---------- 解析、套路与变式 ----------

    def test_one_question_keeps_two_solutions(self):
        outlines = self.repo.analyses(REORDERED, drafts=True)
        self.assertEqual({item["solution_key"] for item in outlines}, {"SOL-D1-FX-STD", "SOL-D1-FX-FAST"})
        self.assertEqual({item["role"] for item in outlines}, {"standard", "shortcut"})
        self.assertTrue(all("content" not in json.dumps(item, ensure_ascii=False) for item in outlines))

    def test_one_strategy_spans_two_question_types(self):
        rows = self.repo.strategy_questions("STR-D1-FX-ENG", drafts=True)
        types = {row["question"]["question_type"] for row in rows}
        self.assertEqual(types, {"single_choice", "calculation"})
        self.assertEqual({row["link"]["role"] for row in rows}, {"preferred", "alternative"})

    def test_strategy_counterexample_is_reachable(self):
        record = self.repo.get("strategy", "STR-D1-FX-ENG", drafts=True)
        self.assertEqual(record["counterexamples"][0]["question_id"], CALCULATION)

    def test_variation_group_links_original_variant_and_counterexample(self):
        groups = self.repo.variations(member_kind="question", member_id=CALCULATION, drafts=True)
        self.assertEqual([item["id"] for item in groups], ["VAR-D1-FX-001"])
        relations = {member["relation"] for member in groups[0]["members"]}
        self.assertEqual(relations, {"original", "variant", "counterexample"})

    # ---------- 旧版混读 ----------

    def test_legacy_paper_without_slots_still_reads(self):
        legacy = self.repo.get("paper", "PAPER-ORIGINAL-000001", drafts=True)
        self.assertIsNotNone(legacy)
        self.assertNotIn("observed_slots", legacy)
        self.assertEqual(self.repo.paper_slots("PAPER-ORIGINAL-000001", drafts=True)["total"], 0)

    def test_legacy_questions_need_no_new_fields(self):
        for qid in ("Q-ORIGINAL-NA-000001", "Q-UNVERIFIED-NA-000001"):
            question = self.repo.get("question", qid, drafts=True)
            self.assertNotIn("answer_status", question)
            self.assertTrue(is_gradable(question))

    def test_legacy_learning_projections_are_unchanged(self):
        revision, tree, entries, redirects = self.repo.learning_snapshot()
        self.assertGreaterEqual(revision, 1)
        self.assertEqual((tree, entries, redirects), self.baseline_projection)
        self.assertEqual(set(entries), {"node", "question", "curriculum", "comparison", "demo"})

    # ---------- 答案安全 ----------

    def test_no_public_slot_projection_carries_an_answer(self):
        for paper_id in (PAPER_A, PAPER_B):
            for item in self.repo.paper_slots(paper_id, drafts=True)["slots"]:
                self.assertNotIn("answer_in_paper", item["slot"])
                if item["question"]:
                    self.assertNotIn("correct_answer", item["question"])

    def test_analysis_text_is_not_searchable(self):
        self.assertEqual(self.repo.search("analysis", "和值次数分布表", drafts=True), [])
        self.assertEqual(len(self.repo.search("analysis", "SOL-D1-FX-FAST", drafts=True)), 1)


if __name__ == "__main__":
    unittest.main()
