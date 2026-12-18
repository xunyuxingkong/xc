import unittest
from xc.learning.model_card import card_markdown, model_card


class FakeRepo:
    def get(self, kind, ident, drafts=False):
        if kind == "node" and ident == "N1":
            return {"meta": {"id": "N1", "title": "和差倍比", "module": "quantitative",
                             "question_ids": ["Q1", "Q2", "Q1"],
                             "learning": {"signals": ["倍比"], "conditions": ["总量不变"]}}, "body": ""}
        if kind == "question":
            return {"id": ident, "revision": 1}
        return None
    def question_strategies(self, qid, drafts=False):
        return [{"applicability": "applicable"}] if qid == "Q1" else [{"applicability": "not_applicable"}]
    def links(self, ident, drafts=False):
        return ["N2"], ["N3"]


class ModelCardTests(unittest.TestCase):
    def test_success_dedup_and_examples(self):
        card = model_card(FakeRepo(), "N1", drafts=True)
        self.assertEqual(card["practice_count"], 2)
        self.assertEqual(len(card["examples"]), 2)
        self.assertIn("怎么认", card_markdown(card))

    def test_degraded_missing_fields_show_gaps(self):
        card = model_card(FakeRepo(), "N1", drafts=True)
        self.assertIn("第一步", card["gaps"])
        self.assertIn("缺口", card_markdown(card))
        self.assertIsNone(model_card(FakeRepo(), "MISSING"))


if __name__ == "__main__":
    unittest.main()
