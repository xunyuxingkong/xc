"""D1 增量契约：原卷题位、深度解析、速解套路与答案状态的校验规则。"""
import copy
import pathlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

from scripts.catalog import ROOT
from scripts.validation import ValidationService

MODULES = ("political_theory", "general_knowledge", "verbal_reasoning",
           "quantitative", "logical_reasoning", "data_analysis")


def occurrence(**overrides):
    item = {
        "schema_version": 1, "id": "OCC-D1-DEMO-001-001",
        "paper_id": "PAPER-D1-DEMO-001", "slot_key": "S001", "ordinal": 1,
        "source_number": "1", "number_basis": "source_order",
        "module": "quantitative", "module_basis": "overview_table",
        "question_id": "Q-ORIGINAL-NA-000011", "question_revision": 1,
        "completeness": "present", "reason": None,
        "option_key_map": {"A": "A", "B": "B", "C": "C", "D": "D"},
        "answer_in_paper": ["C"],
        "material_ids": [], "group_id": None, "source_locator": None,
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def paper(**overrides):
    item = {
        "id": "PAPER-D1-DEMO-001", "profile_id": "PROFILE-ORIGINAL-000001",
        "revision": 1, "group_ids": [],
        "question_ids": ["Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000001"],
        "sequence": ["Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000001"],
        "source_refs": [], "status": "draft",
        "exam_series": "provincial", "region_code": "CN-SC", "exam_year": 2024,
        "exam_date": None, "session_label": None, "variant_raw": "统考",
        "variant_normalized": "tongkao", "source_nature": "第三方题库整理版本，未认证为原卷",
        "question_number_basis": "source_order", "expected_slots": 3,
        "observed_slots": 3, "completeness": "partial",
    }
    item.update(overrides)
    return item


def analysis(**overrides):
    item = {
        "schema_version": 1, "id": "ANA-D1-DEMO-001",
        "question_id": "Q-ORIGINAL-NA-000011", "question_revision": 1,
        "solution_key": "SOL-D1-STD", "role": "standard", "origin": "own_analysis",
        "layers": {"l3_standard": {"content": "先求出两数和值，再比较。"}},
        "references": ["QR-CMB-02-001"], "evidence": {"kind": "manual_review"},
        "source_ref": None, "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def strategy(**overrides):
    item = {
        "schema_version": 1, "id": "STR-D1-ENG-LCM", "module": "quantitative",
        "title": "工作总量取工期最小公倍数", "method_ids": ["M-001"],
        "node_ids": ["QR-ENG-01-001"], "reference_ids": ["F-ENG-01-001-01"],
        "conditions": ["两人或多人合作同一工作量", "各自效率恒定"],
        "exclusions": ["效率随时间变化时不适用"],
        "steps": ["取各工期最小公倍数为总量", "分别求出各自效率"],
        "counterexamples": [], "source_refs": [], "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


def strategy_link(**overrides):
    item = {
        "schema_version": 1, "id": "QSL-D1-DEMO-001",
        "question_id": "Q-ORIGINAL-NA-000001", "question_revision": 1,
        "strategy_id": "STR-D1-ENG-LCM", "solution_key": None,
        "role": "preferred", "applicability": "applicable",
        "matched_conditions": ["同一工作量", "恒定效率"],
        "evidence": {"kind": "verified_calc"}, "verification": "verified",
        "status": "draft", "revision": 1,
    }
    item.update(overrides)
    return item


def variation(**overrides):
    item = {
        "schema_version": 1, "id": "VAR-D1-DEMO-001", "module": "quantitative",
        "title": "等差和值模型变式", "origin": "original",
        "members": [
            {"kind": "question", "id": "Q-ORIGINAL-NA-000011", "relation": "original", "note": None},
            {"kind": "node", "id": "QR-CMB-02-001", "relation": "variant", "note": None},
        ],
        "changed_conditions": ["允许重复选取"], "source_refs": [],
        "status": "draft", "version": 1,
    }
    item.update(overrides)
    return item


class D1ContractTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items), encoding="utf-8")

    def write_yaml(self, relative, item):
        import yaml
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def errors(self):
        return ValidationService(self.root).validate().errors

    def seed(self):
        """写入一组通过全部规则的新实体，作为各反例的基线。"""
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper()])
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
            occurrence(id="OCC-D1-DEMO-001-003", slot_key="S003", ordinal=3, source_number="3",
                       question_id="Q-ORIGINAL-NA-000001", completeness="incomplete",
                       reason="缺图", option_key_map=None, answer_in_paper=None),
        ])
        self.write_jsonl("questions/analyses/d1-demo.jsonl", [analysis()])
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [strategy_link()])
        self.write_yaml("knowledge/learning/strategies/STR-D1-ENG-LCM.yaml", strategy())
        self.write_yaml("knowledge/learning/variations/VAR-D1-DEMO-001.yaml", variation())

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

    def edit_occurrence(self, index=0, **changes):
        path = self.root / "questions/occurrence/d1-demo.jsonl"
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        rows[index].update(changes)
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", rows)

    # ---------- 基线与 schema 本身 ----------

    def test_baseline_copy_still_validates(self):
        self.assertEqual(self.errors(), [])

    def test_new_schemas_are_valid_and_reject_unknown_properties(self):
        for name in ("occurrence", "analysis", "strategy", "strategy_link", "variation"):
            schema = json.loads((self.root / f"schemas/{name}.schema.json").read_text(encoding="utf-8"))
            Draft202012Validator.check_schema(schema)
            sample = {"occurrence": occurrence(), "analysis": analysis(), "strategy": strategy(),
                      "strategy_link": strategy_link(), "variation": variation()}[name]
            self.assertTrue(Draft202012Validator(schema).is_valid(sample), name)
            self.assertFalse(Draft202012Validator(schema).is_valid(dict(sample, unknown_field=1)), name)

    def test_seeded_fixture_validates(self):
        self.seed()
        self.assertEqual(self.errors(), [])

    # ---------- 题位 ----------

    def test_missing_slot_allows_null_question(self):
        self.seed()
        self.assertEqual(self.errors(), [])

    def test_present_slot_requires_question(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(question_id=None, question_revision=None, completeness="present")])
        self.assertTrue(any("question_id" in message or "question_revision" in message for message in self.errors()))

    def test_missing_slot_requires_reason(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(question_id=None, question_revision=None, completeness="missing", reason=None)])
        self.assertTrue(any("reason" in message for message in self.errors()))

    def test_duplicate_slot_key_rejected(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(), occurrence(id="OCC-D1-DEMO-001-009", ordinal=9)])
        self.assertTrue(any("题位重复" in message for message in self.errors()))

    def test_duplicate_ordinal_rejected(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(), occurrence(id="OCC-D1-DEMO-001-009", slot_key="S009")])
        self.assertTrue(any("题位序号重复" in message for message in self.errors()))

    def test_observed_slots_mismatch_rejected(self):
        self.seed()
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper(observed_slots=99)])
        self.assertTrue(any("观测题位数" in message for message in self.errors()))

    def test_option_map_must_be_bijective(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(option_key_map={"A": "A", "B": "A", "C": "C", "D": "D"}, answer_in_paper=None)])
        self.assertTrue(any("一一对应" in message for message in self.errors()))

    def test_option_map_must_target_canonical_keys(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(option_key_map={"A": "A", "B": "B", "C": "C", "D": "Z"}, answer_in_paper=None)])
        self.assertTrue(any("规范选项键" in message for message in self.errors()))

    def test_answer_in_paper_must_match_canonical_answer(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [occurrence(answer_in_paper=["A"])])
        self.assertTrue(any("本卷答案与规范答案不一致" in message for message in self.errors()))

    def test_answer_in_paper_requires_option_map(self):
        self.seed()
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(option_key_map=None, answer_in_paper=["C"])])
        self.assertTrue(any("option_key_map" in message for message in self.errors()))

    def test_reordered_options_keep_paper_answer(self):
        """选项顺序不同的卷：映射后仍应与规范答案一致。"""
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper(
            question_ids=["Q-ORIGINAL-NA-000011"], sequence=["Q-ORIGINAL-NA-000011"],
            expected_slots=1, observed_slots=1, completeness="complete")])
        self.write_jsonl("questions/occurrence/d1-demo.jsonl", [
            occurrence(option_key_map={"A": "D", "B": "C", "C": "B", "D": "A"}, answer_in_paper=["B"])])
        self.assertEqual(self.errors(), [])

    def test_slot_question_must_be_listed_in_paper(self):
        self.seed()
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper(question_ids=["Q-ORIGINAL-NA-000011"],
                                                                sequence=["Q-ORIGINAL-NA-000011"])])
        self.assertTrue(any("题位中的题目未列入试卷" in message for message in self.errors()))

    def test_paper_question_must_have_slot(self):
        self.seed()
        self.write_jsonl("questions/paper/d1-demo.jsonl", [
            paper(question_ids=["Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000001", "Q-ORIGINAL-NA-000002"],
                  sequence=["Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000001", "Q-ORIGINAL-NA-000002"])])
        self.assertTrue(any("试卷中的题目没有对应题位" in message for message in self.errors()))

    def test_paper_without_slots_requires_sequence(self):
        self.write_jsonl("questions/paper/d1-demo.jsonl", [paper(question_ids=[], sequence=[])])
        self.assertTrue(any("必须填写顺序" in message for message in self.errors()))

    def test_legacy_paper_still_validates(self):
        """没有题位记录的旧卷不受新规则影响。"""
        self.assertEqual(self.errors(), [])

    # ---------- 答案状态 ----------

    def test_disputed_question_allows_empty_answer(self):
        self.edit_question("Q-ORIGINAL-NA-000011", answer_status="disputed", correct_answer=[],
                           answer_dispute_reason="来源给出两个字母答案")
        self.assertEqual(self.errors(), [])

    def test_provided_question_rejects_empty_answer(self):
        self.edit_question("Q-ORIGINAL-NA-000011", correct_answer=[])
        self.assertTrue(any("non-empty" in message or "答案为空" in message for message in self.errors()))

    def test_disputed_question_without_grading_valid(self):
        path = self.root / "questions/original/questions.jsonl"
        lines = path.read_text(encoding="utf-8").splitlines()
        item = json.loads(lines[0])
        self.assertEqual(item["id"], "Q-ORIGINAL-NA-000001")
        item.pop("grading", None)
        item.update(answer_status="unknown", correct_answer=[], answer_dispute_reason="来源未给出答案")
        lines[0] = json.dumps(item, ensure_ascii=False)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.assertEqual(self.errors(), [])

    def test_disputed_question_rejects_grading(self):
        self.edit_question("Q-ORIGINAL-NA-000001", answer_status="unknown", correct_answer=[],
                           answer_dispute_reason="来源未给出答案")
        self.assertTrue(any("grading" in message for message in self.errors()))

    def test_unverified_source_may_carry_exam_info_when_draft(self):
        self.edit_question("Q-ORIGINAL-NA-000011", source={
            "type": "exam", "exam": "四川省考", "region": "四川", "year": 2024, "paper": "统考",
            "number": 55, "reference": "第三方题库整理版本", "verified": False,
            "verification_state": "unverified"})
        self.assertEqual(self.errors(), [])

    def test_published_labeled_unverified_source_allowed(self):
        # 五口径：整理版/回忆版标注后可发布，不宣称官方原卷。
        self.edit_question("Q-ORIGINAL-NA-000011", status="published", source={
            "type": "exam", "exam": "四川省考", "region": "四川", "year": 2024, "paper": "统考",
            "number": 55, "reference": "第三方题库整理版本，未认证为官方原卷",
            "verified": False, "verification_state": "unverified"})
        self.assertEqual(self.errors(), [])

    def test_published_unlabeled_unverified_source_rejected(self):
        self.edit_question("Q-ORIGINAL-NA-000011", status="published", source={
            "type": "exam", "exam": "四川省考", "region": "四川", "year": 2024, "paper": "统考",
            "number": 55, "reference": "某题库", "verified": False,
            "verification_state": "unverified"})
        self.assertTrue(any("未核实" in m or "须标注" in m for m in self.errors()))

    def test_published_disputed_source_rejected(self):
        self.edit_question("Q-ORIGINAL-NA-000011", status="published", source={
            "type": "exam", "exam": "四川省考", "region": "四川", "year": 2024, "paper": "统考",
            "number": 55, "reference": "回忆版", "verified": False,
            "verification_state": "disputed"})
        self.assertTrue(any("争议" in m for m in self.errors()))

    def test_verification_state_must_agree_with_verified(self):
        self.edit_question("Q-ORIGINAL-NA-000011", source={
            "type": "original", "exam": None, "region": None, "year": None, "paper": None,
            "number": None, "reference": "原创练习", "verified": False,
            "verification_state": "verified"})
        self.assertTrue(any("核验状态与 verified 不一致" in message for message in self.errors()))

    def test_node_link_must_match_reference(self):
        self.edit_question("Q-ORIGINAL-NA-000011", node_links=[
            {"node_id": "QR-CMB-02-001", "relation": "related", "reason": None, "status": "draft"}])
        self.assertTrue(any("关系与引用不一致" in message for message in self.errors()))

    def test_node_link_may_annotate_existing_reference(self):
        self.edit_question("Q-ORIGINAL-NA-000011", node_links=[
            {"node_id": "QR-CMB-02-001", "relation": "primary", "reason": "题干直接考查和值相等", "status": "draft"}])
        self.assertEqual(self.errors(), [])

    # ---------- 深度解析 ----------

    def test_analysis_duplicate_solution_key_rejected(self):
        self.seed()
        self.write_jsonl("questions/analyses/d1-demo.jsonl", [
            analysis(), analysis(id="ANA-D1-DEMO-002")])
        self.assertTrue(any("解法键重复" in message for message in self.errors()))

    def test_analysis_source_origin_requires_source_ref(self):
        self.seed()
        self.write_jsonl("questions/analyses/d1-demo.jsonl", [
            analysis(origin="source_analysis", source_ref=None)])
        self.assertTrue(any("source_ref" in message for message in self.errors()))

    def test_analysis_unknown_reference_rejected(self):
        self.seed()
        self.write_jsonl("questions/analyses/d1-demo.jsonl", [analysis(references=["QR-NOPE-01-001"])])
        self.assertTrue(any("引用不存在" in message for message in self.errors()))

    def test_analysis_revision_may_not_exceed_question(self):
        self.seed()
        self.write_jsonl("questions/analyses/d1-demo.jsonl", [analysis(question_revision=9)])
        self.assertTrue(any("修订高于当前题目" in message for message in self.errors()))

    # ---------- 套路与关联 ----------

    def test_strategy_link_applicable_requires_verified(self):
        self.seed()
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [
            strategy_link(verification="unverified")])
        self.assertTrue(any("可用关联必须经过验证" in message for message in self.errors()))

    def test_strategy_link_unknown_solution_key_rejected(self):
        self.seed()
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [
            strategy_link(solution_key="SOL-NOPE")])
        self.assertTrue(any("解法键不存在" in message for message in self.errors()))

    def test_strategy_link_duplicate_rejected(self):
        self.seed()
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [
            strategy_link(), strategy_link(id="QSL-D1-DEMO-002")])
        self.assertTrue(any("关联重复" in message for message in self.errors()))

    def test_strategy_link_rejected_coexists_with_preferred(self):
        self.seed()
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [
            strategy_link(),
            strategy_link(id="QSL-D1-DEMO-002", role="rejected",
                          applicability="inapplicable", matched_conditions=[],
                          verification="verified")])
        self.assertFalse(any("关联重复" in message for message in self.errors()))

    def _unclassified_question(self, **changes):
        import glob as _glob
        for name in _glob.glob(str(self.root / "questions/**/*.jsonl"), recursive=True):
            for line in pathlib.Path(name).read_text(encoding="utf-8").splitlines():
                item = json.loads(line)
                if item.get("id") == "Q-ORIGINAL-NA-000001":
                    item = copy.deepcopy(item)
                    item.update(id="Q-SYNTH-UNCLASS-000001", primary_node_id=None,
                                related_node_ids=[], classification_status="unclassified",
                                node_links=[], status="draft")
                    item.update(changes)
                    return item
        raise AssertionError("seed question not found")

    def test_unclassified_question_without_primary_node_is_valid(self):
        self.write_jsonl("questions/imported/unclassified.jsonl",
                         [self._unclassified_question()])
        self.assertEqual(self.errors(), [])

    def test_unclassified_question_may_not_be_published(self):
        self.write_jsonl("questions/imported/unclassified.jsonl",
                         [self._unclassified_question(status="published")])
        self.assertTrue(self.errors())

    def test_null_primary_requires_unclassified_status(self):
        item = self._unclassified_question()
        del item["classification_status"]
        self.write_jsonl("questions/imported/unclassified.jsonl", [item])
        self.assertTrue(self.errors())

    def test_strategy_reference_must_belong_to_node(self):
        self.seed()
        self.write_yaml("knowledge/learning/strategies/STR-D1-ENG-LCM.yaml",
                        strategy(reference_ids=["F-DA-RATE-01-001-01"]))
        self.assertTrue(any("不属于所引用的知识节点" in message for message in self.errors()))

    def test_strategy_cross_module_node_rejected(self):
        self.seed()
        self.write_yaml("knowledge/learning/strategies/STR-D1-ENG-LCM.yaml",
                        strategy(node_ids=["DA-RATE-01-001"]))
        self.assertTrue(any("模块不一致" in message for message in self.errors()))

    def test_rejected_role_requires_inapplicable(self):
        self.seed()
        self.write_jsonl("questions/strategy_links/d1-demo.jsonl", [
            strategy_link(role="rejected", applicability="applicable")])
        self.assertTrue(any("applicability" in message for message in self.errors()))

    # ---------- 变式 ----------

    def test_variation_requires_original_member(self):
        self.seed()
        self.write_yaml("knowledge/learning/variations/VAR-D1-DEMO-001.yaml", variation(members=[
            {"kind": "question", "id": "Q-ORIGINAL-NA-000011", "relation": "variant", "note": None},
            {"kind": "node", "id": "QR-CMB-02-001", "relation": "variant", "note": None},
        ]))
        self.assertTrue(any("必须包含原始成员" in message for message in self.errors()))

    def test_variation_cross_module_member_rejected(self):
        self.seed()
        self.write_yaml("knowledge/learning/variations/VAR-D1-DEMO-001.yaml", variation(members=[
            {"kind": "question", "id": "Q-ORIGINAL-NA-000011", "relation": "original", "note": None},
            {"kind": "question", "id": "Q-ORIGINAL-NA-000010", "relation": "variant", "note": None},
        ]))
        self.assertTrue(any("模块不一致" in message for message in self.errors()))

    # ---------- 题号语义（A2-02） ----------

    def test_original_number_is_optional_and_kept_apart_from_source_order(self):
        self.seed()
        self.edit_occurrence(0, original_number="45")
        self.assertEqual(self.errors(), [])
        result = ValidationService(self.root).validate()
        self.assertEqual(result.records["occurrence"]["OCC-D1-DEMO-001-001"]["original_number"], "45")
        self.assertEqual(result.records["occurrence"]["OCC-D1-DEMO-001-001"]["number_basis"], "source_order")

    def test_legacy_original_number_basis_without_optional_field_is_valid(self):
        self.seed()
        self.edit_occurrence(0, number_basis="original_number")
        self.assertEqual(self.errors(), [])

    def test_source_order_cannot_be_recorded_as_original_number(self):
        self.seed()
        self.edit_occurrence(0, original_number="1")
        messages = self.errors()
        self.assertTrue(any("来源序号不能作为原卷题号" in message for message in messages), messages)

    def test_original_number_basis_must_match_source_number(self):
        self.seed()
        self.edit_occurrence(0, number_basis="original_number", original_number="2")
        messages = self.errors()
        self.assertTrue(any("原卷题号与题号依据不一致" in message for message in messages), messages)

    def test_original_number_basis_requires_a_number(self):
        self.seed()
        self.edit_occurrence(0, number_basis="original_number", source_number=None)
        messages = self.errors()
        self.assertTrue(any("source_number" in message for message in messages), messages)

    def test_duplicate_source_registry_id_rejected(self):
        self.seed()
        import yaml
        path = self.root / "knowledge/sources.yaml"
        sources = yaml.safe_load(path.read_text(encoding="utf-8"))
        sources.append(dict(sources[0]))
        path.write_text(yaml.safe_dump(sources, allow_unicode=True, sort_keys=False), encoding="utf-8")
        messages = self.errors()
        self.assertTrue(any("ID 重复" in message and sources[0]["id"] in message for message in messages), messages)

    def test_unknown_source_reference_rejected(self):
        self.seed()
        self.edit_occurrence(0, source_ref="SRC-NOT-REGISTERED-001")
        messages = self.errors()
        self.assertTrue(any("来源不存在 SRC-NOT-REGISTERED-001" in message for message in messages), messages)

    # ---------- 兼容性 ----------

    def test_old_records_need_no_new_fields(self):
        """现有 12 道题、1 张卷、6 部教材不含任何新字段，仍必须通过。"""
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        self.assertEqual(len(result.questions), 12)
        self.assertEqual(len(result.records["paper"]), 1)
        self.assertEqual(result.records.get("occurrence", {}), {})
        self.assertEqual(result.records.get("analysis", {}), {})
        self.assertEqual(result.records.get("strategy_link", {}), {})
        self.assertEqual(result.records.get("strategy", {}), {})
        self.assertEqual(result.records.get("variation", {}), {})

    def test_module_enum_unchanged(self):
        schema = json.loads((self.root / "schemas/occurrence.schema.json").read_text(encoding="utf-8"))
        self.assertEqual(tuple(schema["properties"]["module"]["enum"]), MODULES)
        self.assertEqual(copy.deepcopy(schema["properties"]["module"]["enum"]), list(MODULES))


if __name__ == "__main__":
    unittest.main()
