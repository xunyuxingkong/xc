"""P0-2: two-question common-structure comparison (self-authored fixtures).

Acceptance scene from the S1 review: cooperative construction vs
two-pipe filling share one total, full-time simultaneity, and additive
rates; turning one pipe into drainage flips a sign, and joining midway
forces segmentation.  Those switch reasons come from registered
exclusions/counterexamples/variation data, not stem inference.
"""
import unittest

from xc.learning.structure_comparison import comparison_markdown, structure_comparison

NODE = {"id": "QR-ENG-01-002", "formulas": [
    {"variables": [{"symbol": "W", "meaning": "同一总量"},
                   {"symbol": "r", "meaning": "单位时间效率"}]}]}
STRATEGY = {"id": "STR-WORK", "title": "效率相加",
            "conditions": ["同一总量", "全程同时", "效率可加"],
            "steps": ["先把总量设为 1，写出各自效率", "效率相加求合作时间"],
            "exclusions": ["一管改为排水时效率符号为负，不能直接相加"],
            "counterexamples": [{"id": "CE-1",
                                 "description": "中途加入须先分段，再对每段用效率相加"}]}
CONDITIONS = ["同一总量", "全程同时", "效率可加"]


def question(qid, stem, node="QR-ENG-01-002", source="original"):
    return {"id": qid, "revision": 1, "stem": stem, "primary_node_id": node,
            "source": {"type": source}, "status": "draft"}


def link(qid, conditions=CONDITIONS, **overrides):
    item = {"id": f"L-{qid}", "question_id": qid, "question_revision": 1,
            "strategy_id": "STR-WORK", "role": "preferred",
            "applicability": "applicable", "verification": "verified",
            "matched_conditions": list(conditions)}
    item.update(overrides)
    return {"link": item, "strategy": STRATEGY}


class FakeRepo:
    def variations(self, member_kind=None, member_id=None, drafts=False):
        if member_id == "Q-PIPE":
            return [{"id": "VAR-1", "title": "排水变式",
                     "changed_conditions": ["一管改为排水，效率符号变化"]}]
        return []


class StructureComparisonTests(unittest.TestCase):
    def setUp(self):
        self.questions = [
            question("Q-BUILD", "甲乙两队合作修一条路，甲单独需 6 天，乙单独需 3 天。"),
            question("Q-PIPE", "两根进水管同时注满一池，甲管单独需 6 小时，乙管需 3 小时。",
                     node="QR-ENG-01-003", source="exam"),
            question("Q-OTHER", "无关题。"),
        ]
        self.rows = {"Q-BUILD": [link("Q-BUILD")],
                     "Q-PIPE": [link("Q-PIPE", CONDITIONS + ["注水方向相同"])],
                     "Q-OTHER": [link("Q-OTHER", verification="unverified",
                                      applicability="unverified")]}

    def test_cooperation_vs_filling_common_structure_and_switch(self):
        card = structure_comparison(FakeRepo(), NODE, self.questions, self.rows, drafts=True)
        self.assertEqual(card["demonstration_ids"], ["Q-BUILD", "Q-PIPE"])
        self.assertEqual(card["common_conditions"], sorted(CONDITIONS))
        self.assertIn("同一总量", card["common_relation"])
        self.assertIn("效率相加", card["common_relation"])
        for example in card["examples"]:
            self.assertTrue(example["key_conditions"])
            self.assertIn("W：同一总量", example["variable_roles"])
            self.assertIn("总量设为 1", example["first_step"])
        switch = "；".join(card["switch_reasons"])
        self.assertIn("排水", switch)
        self.assertIn("符号", switch)
        self.assertIn("中途加入须先分段", switch)
        self.assertEqual(card["excluded_from_unseen"], ["Q-BUILD", "Q-PIPE"])
        text = comparison_markdown(card)
        self.assertIn("共同结构", text)
        self.assertIn("示范题不进入未见集", text)

    def test_insufficient_verified_relations_is_gap_not_inference(self):
        rows = {"Q-BUILD": [link("Q-BUILD")],
                "Q-PIPE": [link("Q-PIPE", verification="unverified",
                                applicability="unverified")]}
        card = structure_comparison(FakeRepo(), NODE, self.questions[:2], rows, drafts=True)
        self.assertEqual(card["examples"], [])
        self.assertIn("不能生成", card["gaps"][0])
        self.assertIn("缺口", comparison_markdown(card))


if __name__ == "__main__":
    unittest.main()
