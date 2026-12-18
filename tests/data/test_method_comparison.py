"""A5-04/05 单卡方法比较：多法并列、单法缺口、拒绝换法、耗时来源。"""
import unittest

from xc.learning.method_comparison import comparison_markdown, method_comparison


def strategy(identifier, title, **overrides):
    item = {"id": identifier, "title": title, "status": "draft",
            "node_ids": ["QR-ENG-01-001"], "conditions": ["同一工作量"],
            "exclusions": ["效率变化时停用"], "steps": ["设总量", "求效率和"],
            "counterexamples": [{"id": "CE-1", "description": "中途加入改变效率结构"}]}
    item.update(overrides)
    return item


def link(identifier, strategy_id, **overrides):
    item = {"id": identifier, "question_id": "Q1", "question_revision": 2,
            "strategy_id": strategy_id, "solution_key": None, "role": "alternative",
            "applicability": "applicable", "matched_conditions": ["恒定效率"],
            "evidence": {"kind": "verified_calc"}, "verification": "verified",
            "status": "draft", "revision": 1}
    item.update(overrides)
    return item


class FakeRepo:
    def __init__(self, rows, analyses=()):
        self.rows, self._analyses = rows, list(analyses)

    def get(self, kind, ident, drafts=False):
        return {"id": "Q1", "revision": 2} if kind == "question" and ident == "Q1" else None

    def question_strategies(self, question_id, drafts=False):
        return self.rows

    def analyses(self, question_id, drafts=False, revealed=False):
        assert revealed
        return self._analyses


class MethodComparisonTests(unittest.TestCase):
    def test_two_methods_compare_with_bound_analysis_and_timing_source(self):
        rows = [
            {"link": link("L1", "S1", role="preferred", solution_key="SOL-1"),
             "strategy": strategy("S1", "赋值法")},
            {"link": link("L2", "S2"), "strategy": strategy(
                "S2", "单位量法", steps=["设单位量", "列比例式"])},
            {"link": link("L3", "S3", role="rejected", applicability="inapplicable"),
             "strategy": strategy("S3", "失效套公式", exclusions=["一进一排时方向相反"])},
            {"link": link("L4", "S4", verification="unverified", applicability="unverified"),
             "strategy": strategy("S4", "未核方法")},
            {"link": link("L5", "S5", question_revision=1),
             "strategy": strategy("S5", "旧修订方法")},
        ]
        analyses = [{"id": "A1", "question_revision": 2, "solution_key": "SOL-1",
                     "layers": {"l3_standard": {"content": "总量除以效率和。"}}},
                    {"id": "A2", "question_revision": 2, "solution_key": "SOL-OTHER",
                     "layers": {"l3_standard": {"content": "不应挂载。"}}}]
        card = method_comparison(FakeRepo(rows, analyses), "Q1", drafts=True,
                                 selected_strategy_id="S1", elapsed_ms=42000)
        self.assertTrue(card["comparable"])
        self.assertEqual([item["strategy_id"] for item in card["methods"]], ["S1", "S2"])
        self.assertIn("同一工作量", card["common_conditions"])
        first, second = card["methods"]
        self.assertEqual(first["first_step"], "设总量")
        self.assertTrue(any("总量除以效率和" in text for text in first["key_calculation"]))
        self.assertIn("本次作答实测 42.0 秒", first["timing_source"])
        self.assertIn("不宣称最快", second["timing_source"])
        self.assertTrue(any("solution_key" in gap for gap in second["gaps"]))
        self.assertNotIn("不应挂载", comparison_markdown(card))
        self.assertEqual([item["strategy_id"] for item in card["rejected"]], ["S3"])
        self.assertTrue(any("反例换法" in text and "一进一排" in text
                            for text in card["switch_prompts"]))
        self.assertEqual([item["strategy_id"] for item in card["unknown"]], ["S4"])
        markdown = comparison_markdown(card)
        for label in ("单卡方法比较", "条件", "第一步", "关键计算", "适用边界", "耗时来源"):
            self.assertIn(label, markdown)

    def test_single_method_shows_gap_without_fabricating_second(self):
        rows = [{"link": link("L1", "S1"), "strategy": strategy("S1", "赋值法")}]
        card = method_comparison(FakeRepo(rows), "Q1", drafts=True)
        self.assertFalse(card["comparable"])
        self.assertEqual(len(card["methods"]), 1)
        self.assertTrue(any("第二方法缺口" in gap for gap in card["gaps"]))
        self.assertTrue(any("常规保底" in text for text in card["switch_prompts"]))
        self.assertIn("不伪造", comparison_markdown(card))

    def test_no_verified_method_and_missing_question_degrade(self):
        rows = [{"link": link("L1", "S1", verification="disputed",
                              applicability="unverified"),
                 "strategy": strategy("S1", "争议方法", steps=[], exclusions=[])}]
        card = method_comparison(FakeRepo(rows), "Q1", drafts=True)
        self.assertEqual(card["methods"], [])
        self.assertTrue(any("没有已核适用方法" in gap for gap in card["gaps"]))
        self.assertIn("缺口", comparison_markdown(card))
        self.assertIsNone(method_comparison(FakeRepo([]), "MISSING"))
        self.assertEqual(comparison_markdown(None), "")


if __name__ == "__main__":
    unittest.main()
