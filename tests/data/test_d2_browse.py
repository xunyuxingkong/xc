"""D2 原卷浏览：浏览轴、原卷树、题位阅读文本与各轴题目范围。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import ROOT
from xc.learning.browse import (
    AXES, BrowseScope, paper_label, paper_source_line, paper_tree, scope_question_ids,
    slot_label, slot_markdown, slot_number_label,
)
from xc.repository import Repository

from tests.data.test_d1_contract import analysis, occurrence, paper, variation


class BrowseScopeTests(unittest.TestCase):
    def test_unknown_axis_is_rejected(self):
        with self.assertRaises(ValueError):
            BrowseScope(axis="chapter")

    def test_paper_axis_requires_a_paper(self):
        with self.assertRaises(ValueError):
            BrowseScope(axis="paper")

    def test_key_carries_axis_and_scope_fields(self):
        scope = BrowseScope(axis="paper", paper_id="PAPER-1", occurrence_id="OCC-1")
        self.assertEqual(scope.key, ("paper", False, "PAPER-1", "OCC-1", None))
        other = BrowseScope(axis="paper", paper_id="PAPER-1", occurrence_id="OCC-2")
        self.assertNotEqual(scope.key, other.key)

    def test_paper_axis_is_module_free(self):
        scope = BrowseScope(axis="paper", paper_id="PAPER-1")
        self.assertIsNone(scope.module)
        self.assertIsNone(scope.learning().module)

    def test_knowledge_axis_delegates_to_learning_scope(self):
        scope = BrowseScope(axis="knowledge", module="quantitative", node_id="QR-CMB-02-001",
                            chapter_id="CH-QR-FOUNDATION-01", drafts=True)
        learning = scope.learning()
        self.assertEqual(learning.node_id, "QR-CMB-02-001")
        self.assertEqual(learning.chapter_id, "CH-QR-FOUNDATION-01")
        self.assertTrue(learning.drafts)

    def test_label_names_the_axis(self):
        self.assertIn("原卷", BrowseScope(axis="paper", paper_id="PAPER-1").label())
        self.assertIn("方法", BrowseScope(axis="method", method_id="M-001").label())

    def test_all_axes_are_declared(self):
        self.assertEqual(AXES, ("paper", "module", "knowledge", "method", "variation"))


class PaperTreeTests(unittest.TestCase):
    def sample(self):
        return [
            paper(id="PAPER-A", exam_series="provincial", region_code="CN-SC", exam_year=2024,
                  session_label="上半年", variant_normalized="shengkao"),
            paper(id="PAPER-B", exam_series="provincial", region_code="CN-SC", exam_year=2023,
                  session_label=None, variant_normalized="shengkao"),
            paper(id="PAPER-C", exam_series="national", region_code=None, exam_year=2025,
                  session_label="副省级", variant_normalized="fushingji"),
            paper(id="PAPER-D", exam_series=None, region_code=None, exam_year=None,
                  session_label=None, variant_normalized=None),
        ]

    def test_groups_by_series_region_year_and_session(self):
        tree = paper_tree(self.sample())
        self.assertEqual([node["label"] for node in tree], ["national", "provincial", "未标注"])
        provincial = tree[1]
        self.assertEqual([region["label"] for region in provincial["regions"]], ["CN-SC"])
        self.assertEqual([year["label"] for year in provincial["regions"][0]["years"]],
                         ["2024 年", "2023 年"])
        self.assertEqual(provincial["count"], 2)

    def test_newest_year_comes_first(self):
        tree = paper_tree(self.sample())
        years = [year["label"] for year in tree[0]["regions"][0]["years"]]
        self.assertEqual(years, ["2025 年"])

    def test_missing_metadata_is_kept_not_dropped(self):
        tree = paper_tree(self.sample())
        self.assertEqual(tree[-1]["label"], "未标注")
        self.assertEqual(tree[-1]["regions"][0]["years"][0]["sessions"][0]["papers"][0]["id"], "PAPER-D")

    def test_counts_add_up(self):
        tree = paper_tree(self.sample())
        self.assertEqual(sum(node["count"] for node in tree), 4)
        self.assertEqual(tree[1]["regions"][0]["count"], 2)

    def test_empty_input_makes_an_empty_tree(self):
        self.assertEqual(paper_tree([]), [])


class PaperLabelTests(unittest.TestCase):
    def test_slot_number_label_keeps_source_order_and_original_number_apart(self):
        self.assertEqual(slot_number_label(occurrence()), "来源序号 1（原卷题号未知）")
        self.assertEqual(slot_number_label(occurrence(original_number="9")),
                         "来源序号 1 · 原卷第 9 题")
        self.assertEqual(slot_number_label(occurrence(number_basis="original_number", source_number="9")),
                         "原卷第 9 题")
        self.assertEqual(slot_number_label(occurrence(number_basis="unknown", source_number="2")),
                         "来源编号 2（编号口径待核）")
        self.assertIn("原卷题号未知",
                      slot_number_label(occurrence(source_number=None, number_basis="unknown")))

    def test_label_shows_variant_completeness_and_slot_counts(self):
        label = paper_label(paper(id="PAPER-A", status="draft", expected_slots=10, observed_slots=8))
        self.assertIn("待审核", label)
        self.assertIn("部分卷", label)
        self.assertIn("8/10 题位", label)

    def test_unknown_paper_details_do_not_invent_a_source(self):
        self.assertIn("尚未登记", paper_source_line({}))
        self.assertEqual(paper_source_line(None), "")

    def test_source_line_lists_exam_region_year_and_session(self):
        line = paper_source_line({"exam_series": "national", "region_code": "CN-SC",
                                  "exam_year": 2024, "session_label": "副省级"})
        self.assertIn("national", line)
        self.assertIn("CN-SC", line)
        self.assertIn("2024 年", line)
        self.assertIn("副省级", line)


class SlotReadingTests(unittest.TestCase):
    def test_missing_slot_shows_its_reason(self):
        slot = occurrence(question_id=None, question_revision=None, completeness="missing",
                          reason="来源未收录本题", option_key_map=None, answer_in_paper=None)
        text = slot_markdown(slot, paper(), None)
        self.assertIn("缺题", text)
        self.assertIn("来源未收录本题", text)
        self.assertIn("题序与题位仍然保留", text)

    def test_present_slot_without_a_visible_question_says_so(self):
        slot = occurrence(option_key_map=None, answer_in_paper=None)
        text = slot_markdown(slot, paper(), None)
        self.assertIn("尚未公开或已下架", text)
        self.assertNotIn("缺题", text)

    def test_analysis_is_collapsed_by_default(self):
        outlines = [{"id": "ANA-1", "solution_key": "SOL-STD", "origin": "own_analysis",
                     "layers": ["l3_standard"]}]
        text = slot_markdown(occurrence(), paper(), {"stem": "题干", "options": []},
                             analyses=outlines, revealed=False)
        self.assertIn("默认折叠", text)
        self.assertNotIn("先求出两数和值", text)

    def test_revealed_analysis_shows_layer_text(self):
        revealed = [{"id": "ANA-1", "solution_key": "SOL-STD", "origin": "own_analysis",
                     "layers": {"l3_standard": {"content": "先求出两数和值"}}}]
        text = slot_markdown(occurrence(), paper(), {"stem": "题干", "options": []},
                             analyses=revealed, revealed=True)
        self.assertIn("先求出两数和值", text)
        self.assertIn("自研解析", text)

    def test_reading_text_never_contains_answers(self):
        question = {"stem": "题干", "options": [{"key": "A", "text": "甲"}], "correct_answer": ["A"]}
        slot = occurrence()
        text = slot_markdown(slot, paper(), question, analyses=[{"id": "A", "layers": ["l1"]}])
        for token in ("correct_answer", "answer_in_paper", "option_key_map", "答案）"):
            self.assertNotIn(token, text)

    def test_image_options_render_as_attachments(self):
        question = {"stem": "题干", "options": [{"key": "A", "alt": "图形选项", "asset_ids": ["PIC"]}]}
        text = slot_markdown(occurrence(), paper(), question)
        self.assertIn("![选项 A 附图](xc-asset:PIC)", text)

    def test_slot_labels_mark_disputed_and_missing(self):
        self.assertIn("缺题", slot_label(occurrence(completeness="missing")))
        self.assertIn("有争议", slot_label(occurrence(completeness="disputed")))
        self.assertIn("题目未公开", slot_label(occurrence()))


class LayerReadingTests(unittest.TestCase):
    layers = {"l3_standard": {"content": "常规解：求最小公倍数"},
              "l4_shortcut": {"content": "速解：效率即六分之一"}}

    def render(self, **kwargs):
        item = {"id": "ANA-1", "solution_key": "SOL-1", "origin": "own_analysis",
                "status": "draft", "layers": self.layers}
        return slot_markdown(occurrence(), paper(), {"stem": "题干", "options": []},
                             analyses=[item], revealed=True, **kwargs)

    def test_all_layers_are_shown_in_order(self):
        text = self.render()
        self.assertLess(text.index("L3 常规解"), text.index("L4 速解"))

    def test_one_layer_can_be_opened_alone(self):
        text = self.render(layers={"l4_shortcut"})
        self.assertIn("速解：效率即六分之一", text)
        self.assertNotIn("常规解：求最小公倍数", text)

    def test_unreviewed_analysis_is_marked_not_published(self):
        self.assertIn("自研解析 · 待审核", self.render())

    def test_published_analysis_is_not_marked(self):
        item = {"id": "ANA-1", "solution_key": "SOL-1", "origin": "own_analysis",
                "status": "published", "layers": self.layers}
        text = slot_markdown(occurrence(), paper(), {"stem": "题干", "options": []},
                             analyses=[item], revealed=True)
        self.assertNotIn("自研解析 · 待审核", text)

    def test_source_analysis_is_labelled_separately(self):
        item = {"id": "ANA-1", "solution_key": "SOL-1", "origin": "source_analysis",
                "status": "published", "layers": self.layers, "source_ref": "SRC-1"}
        text = slot_markdown(occurrence(), paper(), {"stem": "题干", "options": []},
                             analyses=[item], revealed=True)
        self.assertIn("参考解析", text)
        self.assertIn("来源：SRC-1", text)


class StrategyBlockTests(unittest.TestCase):
    question = {"stem": "题干", "options": []}

    def render(self, links):
        return slot_markdown(occurrence(), paper(), self.question, strategies=links)

    def test_applied_strategy_lists_conditions(self):
        text = self.render([{"link": {"strategy_id": "STR-1", "role": "preferred"},
                             "strategy": {"title": "取最小公倍数", "conditions": ["多人合作", "效率恒定"]}}])
        self.assertIn("取最小公倍数", text)
        self.assertIn("多人合作", text)

    def test_rejected_link_lands_in_the_counterexample_section(self):
        text = self.render([{"link": {"strategy_id": "STR-2", "role": "rejected"},
                             "strategy": {"title": "比例速解"}}])
        self.assertIn("### 反例", text)
        self.assertIn("比例速解", text)
        self.assertNotIn("### 方法与套路\n\n- **比例速解**", text)

    def test_missing_strategy_record_is_named_not_invented(self):
        text = self.render([{"link": {"strategy_id": "STR-404", "role": "preferred"}, "strategy": None}])
        self.assertIn("STR-404", text)
        self.assertIn("不可用", text)

    def test_no_link_says_so(self):
        self.assertIn("尚未登记具体套路", self.render([]))


class ScopeQuestionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.write_jsonl("questions/paper/d2-demo.jsonl", [paper()])
        self.write_jsonl("questions/occurrence/d2-demo.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
            occurrence(id="OCC-D1-DEMO-001-003", slot_key="S003", ordinal=3, source_number="3",
                       question_id="Q-ORIGINAL-NA-000001", completeness="present",
                       option_key_map={"A": "A"}, answer_in_paper=["A"]),
        ])
        self.write_jsonl("questions/analyses/d2-demo.jsonl", [analysis()])
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(self.repo.refresh().errors, ())

    def write_jsonl(self, relative, items):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

    def test_public_slots_keep_original_number_without_answer_mapping(self):
        self.write_jsonl("questions/occurrence/d2-demo.jsonl", [
            occurrence(original_number="45"),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
            occurrence(id="OCC-D1-DEMO-001-003", slot_key="S003", ordinal=3, source_number="3",
                       question_id="Q-ORIGINAL-NA-000001", completeness="present",
                       option_key_map={"A": "A"}, answer_in_paper=["A"]),
        ])
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        slot = self.repo.paper_slots("PAPER-D1-DEMO-001", drafts=True)["slots"][0]["slot"]
        self.assertEqual(slot["number_basis"], "source_order")
        self.assertEqual(slot["original_number"], "45")
        self.assertNotIn("answer_in_paper", slot)
        self.assertNotIn("option_key_map", slot)

    def test_paper_axis_keeps_slot_order_and_skips_missing(self):
        scope = BrowseScope(axis="paper", paper_id="PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope),
                         ("Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000001"))

    def test_paper_axis_does_not_dedupe_two_slots_of_one_question(self):
        self.write_jsonl("questions/paper/d2-demo.jsonl",
                         [paper(expected_slots=2, observed_slots=2,
                               question_ids=["Q-ORIGINAL-NA-000011"],
                               sequence=["Q-ORIGINAL-NA-000011"])])
        self.write_jsonl("questions/occurrence/d2-demo.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       completeness="present", option_key_map={"A": "A", "B": "B", "C": "C", "D": "D"},
                       answer_in_paper=["C"]),
        ])
        self.repo.refresh(full=True)
        scope = BrowseScope(axis="paper", paper_id="PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope),
                         ("Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000011"))

    def test_occurrence_axis_reads_one_slot(self):
        scope = BrowseScope(axis="paper", paper_id="PAPER-D1-DEMO-001",
                            occurrence_id="OCC-D1-DEMO-001-003", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope), ("Q-ORIGINAL-NA-000001",))

    def test_missing_slot_axis_returns_nothing(self):
        scope = BrowseScope(axis="paper", paper_id="PAPER-D1-DEMO-001",
                            occurrence_id="OCC-D1-DEMO-001-002", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope), ())

    def test_module_axis_returns_only_that_module(self):
        scope = BrowseScope(axis="module", module="verbal_reasoning", drafts=True)
        identifiers = scope_question_ids(self.repo, scope)
        self.assertEqual(identifiers, ("Q-ORIGINAL-NA-000008",))

    def test_knowledge_axis_filters_by_node_membership(self):
        scope = BrowseScope(axis="knowledge", module="quantitative",
                            node_id="QR-ENG-01-001", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope), ("Q-ORIGINAL-NA-000001",))

    def test_method_axis_follows_method_ids(self):
        scope = BrowseScope(axis="method", module="quantitative", method_id="M-001", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope),
                         ("Q-ORIGINAL-NA-000001", "Q-ORIGINAL-NA-000002", "Q-ORIGINAL-NA-000004"))

    def test_variation_axis_returns_question_members(self):
        self.write_yaml("knowledge/learning/variations/VAR-D1-DEMO-001.yaml", variation())
        self.repo.refresh(full=True)
        scope = BrowseScope(axis="variation", variation_id="VAR-D1-DEMO-001", drafts=True)
        self.assertEqual(scope_question_ids(self.repo, scope), ("Q-ORIGINAL-NA-000011",))

    def write_yaml(self, relative, item):
        import yaml
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")

    def test_question_occurrences_span_two_papers(self):
        self.write_jsonl("questions/paper/d2-second.jsonl",
                         [paper(id="PAPER-D1-DEMO-002", question_ids=["Q-ORIGINAL-NA-000011"],
                                sequence=["Q-ORIGINAL-NA-000011"], expected_slots=1, observed_slots=1,
                                exam_year=2023)])
        self.write_jsonl("questions/occurrence/d2-second.jsonl",
                         [occurrence(id="OCC-D1-DEMO-002-001", paper_id="PAPER-D1-DEMO-002",
                                     slot_key="S001", ordinal=1, source_number="11")])
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        rows = self.repo.question_occurrences("Q-ORIGINAL-NA-000011", drafts=True)
        self.assertEqual([(item["paper"]["id"], item["slot"]["source_number"]) for item in rows],
                         [("PAPER-D1-DEMO-001", "1"), ("PAPER-D1-DEMO-002", "11")])
        self.assertNotIn("answer_in_paper", rows[0]["slot"])

    def test_question_occurrences_hide_draft_papers(self):
        self.assertEqual(self.repo.question_occurrences("Q-ORIGINAL-NA-000011"), [])

    def test_draft_slots_are_invisible_without_drafts(self):
        scope = BrowseScope(axis="paper", paper_id="PAPER-D1-DEMO-001")
        self.assertEqual(scope_question_ids(self.repo, scope), ())


if __name__ == "__main__":
    unittest.main()
