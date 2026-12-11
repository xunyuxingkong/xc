"""D1-06 六模块合成 fixture：两个原卷、缺题、选项重排、共享材料、双解法、
同套路跨题型、反例与旧版本混读，全部在隔离目录内运行。

只使用仓库已有的六模块样例题目，不改动真实个人数据库；测试结束前会校验
`data/user.sqlite3` 的字节内容未变化。
"""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import ROOT
from scripts.validation import ValidationService
from xc.drills import DrillService
from xc.repository import Repository
from xc.training import TrainingService

PAPER_A = "PAPER-D1-SIX-001"
PAPER_B = "PAPER-D1-SIX-002"
SHARED_MATERIAL = "MAT-D1-SIX-SHARED"
SHARED_GROUP = "GRP-D1-SIX-SHARED"
STRATEGY = "STR-D1-SIX-LCM"

# 每个模块一个题目，全部是仓库里已有的原创草稿，因此不需要改知识节点。
MODULE_QUESTIONS = {
    "political_theory": "Q-ORIGINAL-NA-000006",
    "general_knowledge": "Q-ORIGINAL-NA-000007",
    "verbal_reasoning": "Q-ORIGINAL-NA-000008",
    "logical_reasoning": "Q-ORIGINAL-NA-000009",
    "data_analysis": "Q-ORIGINAL-NA-000010",
    "quantitative": "Q-ORIGINAL-NA-000011",
}
GROUPED_QUESTIONS = ("Q-ORIGINAL-NA-000001", "Q-ORIGINAL-NA-000003")


def paper(**overrides):
    item = {
        "id": PAPER_A, "profile_id": "PROFILE-ORIGINAL-000001", "revision": 1,
        "group_ids": ["GRP-ORIGINAL-000001"],
        "question_ids": [qid for qid in MODULE_QUESTIONS.values() if qid != "Q-ORIGINAL-NA-000010"],
        "sequence": ["GRP-ORIGINAL-000001",
                     *[qid for qid in MODULE_QUESTIONS.values() if qid != "Q-ORIGINAL-NA-000010"]],
        "source_refs": [], "status": "draft",
        "exam_series": "provincial", "region_code": "CN-SC", "exam_year": 2024,
        "exam_date": None, "session_label": None, "variant_raw": "统考",
        "variant_normalized": "tongkao", "source_nature": "合成 fixture，非真实原卷",
        "question_number_basis": "source_order",
        "expected_slots": 6, "observed_slots": 6, "completeness": "complete",
    }
    item.update(overrides)
    return item


def paper_b(**overrides):
    item = paper(
        id=PAPER_B, group_ids=[SHARED_GROUP], question_ids=["Q-ORIGINAL-NA-000011"],
        sequence=[SHARED_GROUP, "Q-ORIGINAL-NA-000011"],
        expected_slots=4, observed_slots=4, completeness="partial",
        source_nature="合成 fixture：含缺题与选项重排",
    )
    item.update(overrides)
    return item


def occurrence(**overrides):
    item = {
        "schema_version": 1, "id": "OCC-D1-SIX-001-001", "paper_id": PAPER_A,
        "slot_key": "S001", "ordinal": 1, "source_number": "1",
        "number_basis": "source_order", "module": "political_theory",
        "module_basis": "overview_table", "question_id": MODULE_QUESTIONS["political_theory"],
        "question_revision": 1, "completeness": "present", "reason": None,
        "option_key_map": None, "answer_in_paper": None, "material_ids": [], "group_id": None,
        "source_locator": None, "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def analysis(**overrides):
    item = {
        "schema_version": 1, "id": "ANA-D1-SIX-001", "question_id": "Q-ORIGINAL-NA-000011",
        "question_revision": 1, "solution_key": "SOL-SIX-STD", "role": "standard",
        "origin": "own_analysis", "layers": {"l3_standard": {"content": "先算和值再比较。"}},
        "references": ["QR-CMB-02-001"], "evidence": {"kind": "manual_review"},
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def strategy(**overrides):
    item = {
        "schema_version": 1, "id": STRATEGY, "module": "quantitative",
        "title": "取最小公倍数作工作总量", "method_ids": ["M-001"],
        "node_ids": ["QR-ENG-01-001", "QR-CMB-02-001"], "reference_ids": ["F-ENG-01-001-01"],
        "conditions": ["同一工作量", "效率恒定"],
        "exclusions": ["效率随时间变化时不适用"],
        "steps": ["取最小公倍数为总量", "分别求效率"],
        "counterexamples": [{"id": "CEX-D1-SIX-001", "description": "效率逐段变化时总量法失效",
                             "question_id": "Q-ORIGINAL-NA-000003"}],
        "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


def strategy_link(**overrides):
    item = {
        "schema_version": 1, "id": "QSL-D1-SIX-011", "question_id": "Q-ORIGINAL-NA-000011",
        "question_revision": 1, "strategy_id": STRATEGY, "solution_key": "SOL-SIX-SC",
        "role": "preferred", "applicability": "applicable",
        "matched_conditions": ["同一工作量", "效率恒定"],
        "evidence": {"kind": "verified_calc"}, "verification": "verified",
        "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def material(**overrides):
    item = {
        "id": SHARED_MATERIAL, "module": "quantitative", "kind": "text",
        "title": "共享工程材料", "body_markdown": "甲、乙分别独立完成同一项工程。",
        "assets": [], "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def group(**overrides):
    item = {
        "id": SHARED_GROUP, "module": "quantitative", "material_ids": [SHARED_MATERIAL],
        "question_ids": list(GROUPED_QUESTIONS), "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def variation(**overrides):
    item = {
        "schema_version": 1, "id": "VAR-D1-SIX-001", "module": "quantitative",
        "title": "和值模型变式", "origin": "original",
        "members": [
            {"kind": "question", "id": "Q-ORIGINAL-NA-000011", "relation": "original", "note": None},
            {"kind": "node", "id": "QR-CMB-02-001", "relation": "variant", "note": None},
        ],
        "changed_conditions": ["允许重复选取"], "source_refs": [],
        "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


class SixModuleFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.seed()
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        self.training = TrainingService(self.root / "data/user.sqlite3")
        self.drills = DrillService(self.training, self.repo)

    # ---------- fixture ----------

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def write_yaml(self, relative, item):
        import yaml
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def edit_question(self, qid, **changes):
        for path in sorted((self.root / "questions").rglob("*.jsonl")):
            lines = path.read_text(encoding="utf-8").splitlines()
            changed = False
            for index, line in enumerate(lines):
                item = json.loads(line)
                if item.get("id") == qid:
                    item.update(changes)
                    lines[index] = json.dumps(item, ensure_ascii=False)
                    changed = True
            if changed:
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def seed(self):
        """两个原卷 + 六个模块题位 + 共享材料 + 双解法 + 跨题型套路 + 反例。"""
        slots_a = []
        for ordinal, (module, qid) in enumerate(MODULE_QUESTIONS.items(), 1):
            slots_a.append(occurrence(
                id=f"OCC-D1-SIX-001-{ordinal:03d}", slot_key=f"S{ordinal:03d}", ordinal=ordinal,
                source_number=str(ordinal), module=module, question_id=qid,
                group_id="GRP-ORIGINAL-000001" if qid == "Q-ORIGINAL-NA-000010" else None,
                material_ids=["MAT-ORIGINAL-000001"] if qid == "Q-ORIGINAL-NA-000010" else []))
        slots_b = [
            occurrence(id="OCC-D1-SIX-002-001", paper_id=PAPER_B, slot_key="S001", ordinal=1,
                       source_number="1", module="quantitative", question_id=GROUPED_QUESTIONS[0],
                       group_id=SHARED_GROUP, material_ids=[SHARED_MATERIAL]),
            occurrence(id="OCC-D1-SIX-002-002", paper_id=PAPER_B, slot_key="S002", ordinal=2,
                       source_number="2", module="quantitative", question_id=GROUPED_QUESTIONS[1],
                       group_id=SHARED_GROUP, material_ids=[SHARED_MATERIAL]),
            # 选项重排：卷面 A/B/C/D 分别对应规范 C/D/A/B，规范答案 C 在卷面上是 A。
            occurrence(id="OCC-D1-SIX-002-003", paper_id=PAPER_B, slot_key="S003", ordinal=3,
                       source_number="3", module="quantitative", question_id="Q-ORIGINAL-NA-000011",
                       option_key_map={"A": "C", "B": "D", "C": "A", "D": "B"},
                       answer_in_paper=["A"]),
            occurrence(id="OCC-D1-SIX-002-004", paper_id=PAPER_B, slot_key="S004", ordinal=4,
                       source_number="4", module="quantitative", question_id=None,
                       question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
        ]
        self.write_jsonl("questions/paper/d1-six.jsonl", [paper(), paper_b()])
        self.write_jsonl("questions/occurrence/d1-six.jsonl", slots_a + slots_b)
        self.write_jsonl("questions/material/d1-six.jsonl", [material()])
        self.write_jsonl("questions/group/d1-six.jsonl", [group()])
        for qid in GROUPED_QUESTIONS:
            self.edit_question(qid, material_ids=[SHARED_MATERIAL], group_id=SHARED_GROUP)
        self.write_jsonl("questions/analyses/d1-six.jsonl", [
            analysis(id="ANA-D1-SIX-011-STD", question_id="Q-ORIGINAL-NA-000011",
                     solution_key="SOL-SIX-STD", role="standard",
                     layers={"l3_standard": {"content": "常规解法"}}),
            analysis(id="ANA-D1-SIX-011-SC", question_id="Q-ORIGINAL-NA-000011",
                     solution_key="SOL-SIX-SC", role="shortcut",
                     layers={"l4_shortcut": {"content": "速解：直接比较和值"}}),
            analysis(id="ANA-D1-SIX-001-STD", question_id="Q-ORIGINAL-NA-000001",
                     solution_key="SOL-SIX-STD", role="standard",
                     references=["F-ENG-01-001-01"],
                     layers={"l3_standard": {"content": "设总量为 30"}}),
        ])
        self.write_jsonl("questions/strategy_links/d1-six.jsonl", [
            strategy_link(),
            strategy_link(id="QSL-D1-SIX-001", question_id="Q-ORIGINAL-NA-000001",
                          solution_key="SOL-SIX-STD"),
            strategy_link(id="QSL-D1-SIX-003", question_id="Q-ORIGINAL-NA-000003",
                          solution_key=None, role="rejected", applicability="inapplicable",
                          matched_conditions=[], evidence={"kind": "manual_review"},
                          verification="unverified"),
        ])
        self.write_yaml("knowledge/learning/strategies/STR-D1-SIX-LCM.yaml", strategy())
        self.write_yaml("knowledge/learning/variations/VAR-D1-SIX-001.yaml", variation())

    def errors(self):
        return ValidationService(self.root).validate().errors

    def slot(self, paper_id, ordinal):
        return next(item for item in self.repo.paper_slots(paper_id, drafts=True)["slots"]
                    if item["slot"]["ordinal"] == ordinal)

    # ---------- 契约 ----------

    def test_fixture_is_valid_and_covers_six_modules(self):
        self.assertEqual(self.errors(), [])
        modules = {item["slot"]["module"] for item in
                   self.repo.paper_slots(PAPER_A, drafts=True)["slots"]}
        self.assertEqual(modules, set(MODULE_QUESTIONS))

    def test_two_papers_share_one_question(self):
        first = self.repo.paper_slots(PAPER_A, drafts=True)["slots"]
        second = self.repo.paper_slots(PAPER_B, drafts=True)["slots"]
        self.assertIn("Q-ORIGINAL-NA-000011", {item["slot"]["question_id"] for item in first})
        self.assertIn("Q-ORIGINAL-NA-000011", {item["slot"]["question_id"] for item in second})
        occurrences = self.repo.question_occurrences("Q-ORIGINAL-NA-000011", drafts=True)
        self.assertEqual({item["paper"]["id"] for item in occurrences}, {PAPER_A, PAPER_B})

    def test_missing_slot_is_kept_with_reason(self):
        missing = self.slot(PAPER_B, 4)["slot"]
        self.assertIsNone(missing["question_id"])
        self.assertEqual(missing["completeness"], "missing")
        self.assertEqual(missing["reason"], "来源未收录本题")
        self.assertIsNone(self.slot(PAPER_B, 4)["question"])

    def test_reordered_options_expose_paper_labels_only(self):
        slot = self.slot(PAPER_B, 3)
        question = slot["question"]
        self.assertEqual([option["key"] for option in question["options"]], ["A", "B", "C", "D"])
        canonical = {option["key"]: option["text"]
                     for option in self.repo.get("question", "Q-ORIGINAL-NA-000011", drafts=True)["options"]}
        self.assertEqual(question["options"][0]["text"], canonical["C"])
        self.assertNotIn("correct_answer", question)
        self.assertNotIn("answer_in_paper", slot["slot"])
        self.assertNotIn("option_key_map", slot["slot"])

    def test_shared_material_reaches_both_grouped_questions(self):
        for qid in GROUPED_QUESTIONS:
            question = self.repo.get("question", qid, drafts=True)
            self.assertEqual(question["material_ids"], [SHARED_MATERIAL])
        self.assertEqual(self.repo.occurrence_counts(drafts=True)["missing_slots"], 1)

    def test_occurrence_counts_separate_slots_from_questions(self):
        counts = self.repo.occurrence_counts(drafts=True)
        self.assertEqual(counts["slots"], 10)          # 6 + 4 个题位（含缺题）
        self.assertEqual(counts["questions"], 8)       # 000010 出现在两卷，只算一题
        self.assertEqual(counts["missing_slots"], 1)

    def test_two_solutions_and_cross_type_strategy(self):
        analyses = self.repo.analyses("Q-ORIGINAL-NA-000011", drafts=True, revealed=True)
        self.assertEqual({item["role"] for item in analyses}, {"standard", "shortcut"})
        outline = self.repo.analyses("Q-ORIGINAL-NA-000011", drafts=True)[0]
        self.assertIsInstance(outline["layers"], list)   # 只给层名，不给解析正文
        self.assertTrue(all(isinstance(name, str) for name in outline["layers"]))
        linked = self.repo.strategy_questions(STRATEGY, drafts=True)
        types = {row["question"]["question_type"] for row in linked}
        self.assertEqual(types, {"single_choice", "calculation"})

    def test_rejected_link_and_counterexample_are_recorded(self):
        rejected = self.repo.question_strategies("Q-ORIGINAL-NA-000003", drafts=True)
        self.assertEqual([row["link"]["role"] for row in rejected], ["rejected"])
        strategy_item = self.repo.get("strategy", STRATEGY, drafts=True)
        self.assertEqual(strategy_item["counterexamples"][0]["id"], "CEX-D1-SIX-001")

    # ---------- 派生行为 ----------

    def test_drill_keeps_paper_order_and_skips_missing_slot(self):
        drill = self.drills.create_from_paper(PAPER_B, drafts=True)
        self.assertEqual([item["source_number"] for item in drill["items"]], ["1", "2", "3", "4"])
        self.assertEqual([item["gradable"] for item in drill["items"]], [1, 1, 1, 0])
        self.assertEqual(drill["items"][3]["state"], "skipped")
        self.assertEqual(drill["items"][3]["skip_reason"], "来源未收录本题")
        self.assertIn("节选", drill["title"])
        whole = self.drills.create_from_paper(PAPER_A, drafts=True)
        self.assertEqual(len(whole["items"]), 6)
        self.assertTrue(all(item["gradable"] for item in whole["items"]))

    def test_old_revision_records_remain_readable(self):
        """题目升版后，旧解析与旧关联仍可读取，只是不再当作现行适用关系。"""
        self.edit_question("Q-ORIGINAL-NA-000011", revision=2)
        self.assertEqual(self.errors(), [])
        self.repo.refresh(full=True)
        revealed = self.repo.analyses("Q-ORIGINAL-NA-000011", drafts=True, revealed=True)
        self.assertEqual({item["question_revision"] for item in revealed}, {1})
        slot = self.slot(PAPER_A, 6)
        self.assertEqual(slot["slot"]["question_revision"], 1)
        self.assertEqual(slot["question"]["revision"], 2)

    def test_real_user_database_is_untouched(self):
        database = ROOT / "data/user.sqlite3"
        before = hashlib.sha256(database.read_bytes()).hexdigest() if database.exists() else None
        self.repo.refresh(full=True)
        self.drills.create_from_paper(PAPER_A, drafts=True)
        after = hashlib.sha256(database.read_bytes()).hexdigest() if database.exists() else None
        self.assertEqual(before, after)
        self.assertFalse((self.root / "data/user.sqlite3").exists()
                         and (self.root / "data/user.sqlite3").stat().st_size == 0)


if __name__ == "__main__":
    unittest.main()
