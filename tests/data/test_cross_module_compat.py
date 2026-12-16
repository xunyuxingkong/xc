"""A2-04 跨模块题位兼容：仅允许常识判断挂政治理论主节点，原卷模块保持不变。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from random import Random

from scripts.catalog import ROOT
from scripts.import_batch import _join_front_matter, _split_front_matter
from scripts.validation import ValidationService
from xc.learning.recognition import RecognitionService
from xc.repository import Repository
from xc.training import TrainingService

from tests.data.test_d1_contract import occurrence, paper


class CrossModuleCompatibilityTests(unittest.TestCase):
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
        path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in items),
                        encoding="utf-8")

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
                return
        raise AssertionError(qid)

    def edit_node(self, node_id, **changes):
        path = next((self.root / "knowledge").rglob(f"{node_id}.md"))
        meta, body, newline = _split_front_matter(path.read_bytes())
        meta.update(changes)
        path.write_bytes(_join_front_matter(meta, body, newline))

    def errors(self):
        return ValidationService(self.root).validate().errors

    def add_occurrence(self, module="general_knowledge"):
        self.write_jsonl("questions/paper/d1-cross.jsonl", [paper(
            id="PAPER-D1-CROSS-001", question_ids=["Q-ORIGINAL-NA-000007"],
            sequence=["Q-ORIGINAL-NA-000007"], expected_slots=1, observed_slots=1)])
        self.write_jsonl("questions/occurrence/d1-cross.jsonl", [
            occurrence(id="OCC-D1-CROSS-001-001", paper_id="PAPER-D1-CROSS-001",
                       question_id="Q-ORIGINAL-NA-000007", question_revision=2,
                       module=module, option_key_map={"A": "A"}, answer_in_paper=["A"])])

    def link_common_knowledge_question_to_political_node(self):
        self.edit_node("GK-SCI-01-002", question_ids=[])
        self.edit_node("PT-READ-01-001",
                       question_ids=["Q-ORIGINAL-NA-000006", "Q-ORIGINAL-NA-000007"])
        self.edit_question("Q-ORIGINAL-NA-000007",
                           primary_node_id="PT-READ-01-001", related_node_ids=[])

    def test_common_knowledge_question_may_use_political_theory_primary(self):
        self.assertEqual(self.errors(), [])
        self.link_common_knowledge_question_to_political_node()
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        question = result.questions["Q-ORIGINAL-NA-000007"]
        self.assertEqual(question["module"], "general_knowledge")
        self.assertEqual(question["primary_node_id"], "PT-READ-01-001")
        self.assertIn("Q-ORIGINAL-NA-000007", result.nodes["PT-READ-01-001"]["meta"]["question_ids"])

    def test_cross_module_knowledge_may_stay_a_related_link(self):
        self.assertEqual(self.errors(), [])
        self.edit_question("Q-ORIGINAL-NA-000007", related_node_ids=["PT-READ-01-001"])
        self.edit_node("PT-READ-01-001",
                       question_ids=["Q-ORIGINAL-NA-000006", "Q-ORIGINAL-NA-000007"])
        result = ValidationService(self.root).validate()
        self.assertEqual(result.errors, [])
        question = result.questions["Q-ORIGINAL-NA-000007"]
        self.assertEqual((question["module"], question["primary_node_id"]),
                         ("general_knowledge", "GK-SCI-01-002"))
        self.assertEqual(question["related_node_ids"], ["PT-READ-01-001"])

    def test_other_module_pairs_are_still_rejected(self):
        self.assertEqual(self.errors(), [])
        self.edit_node("QR-ENG-01-001", question_ids=[])
        self.edit_node("PT-READ-01-001",
                       question_ids=["Q-ORIGINAL-NA-000006", "Q-ORIGINAL-NA-000001"])
        self.edit_question("Q-ORIGINAL-NA-000001",
                           primary_node_id="PT-READ-01-001", related_node_ids=[])
        errors = self.errors()
        self.assertTrue(any("主知识节点模块不一致" in message for message in errors), errors)

    def test_reverse_direction_is_not_whitelisted(self):
        self.assertEqual(self.errors(), [])
        self.edit_node("PT-READ-01-001", question_ids=[])
        self.edit_node("GK-SCI-01-002",
                       question_ids=["Q-ORIGINAL-NA-000007", "Q-ORIGINAL-NA-000006"])
        self.edit_question("Q-ORIGINAL-NA-000006",
                           primary_node_id="GK-SCI-01-002", related_node_ids=[])
        errors = self.errors()
        self.assertTrue(any("主知识节点模块不一致" in message for message in errors), errors)

    def test_occurrence_keeps_the_source_module_after_cross_module_primary(self):
        self.link_common_knowledge_question_to_political_node()
        self.add_occurrence("general_knowledge")
        self.assertEqual(self.errors(), [])
        self.add_occurrence("political_theory")
        errors = self.errors()
        self.assertTrue(any("题目模块与题位不一致" in message for message in errors), errors)

    def test_repository_keeps_question_in_its_source_module(self):
        self.link_common_knowledge_question_to_political_node()
        self.add_occurrence("general_knowledge")
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        status = repo.refresh()
        self.assertEqual(status.errors, ())
        question = repo.get("question", "Q-ORIGINAL-NA-000007", drafts=True)
        self.assertEqual((question["module"], question["primary_node_id"]),
                         ("general_knowledge", "PT-READ-01-001"))
        general = {item["id"] for item in repo.search(
            "question", module="general_knowledge", drafts=True, limit=-1)}
        political = {item["id"] for item in repo.search(
            "question", module="political_theory", drafts=True, limit=-1)}
        self.assertIn("Q-ORIGINAL-NA-000007", general)
        self.assertNotIn("Q-ORIGINAL-NA-000007", political)
        self.assertIsNotNone(repo.get("node", "PT-READ-01-001", drafts=True))
        page = repo.paper_slots("PAPER-D1-CROSS-001", drafts=True)
        slot = page["slots"][0]
        self.assertEqual(slot["question"]["id"], "Q-ORIGINAL-NA-000007")
        self.assertEqual(slot["question"]["module"], "general_knowledge")
        self.assertEqual(slot["slot"]["module"], "general_knowledge")

    def test_recognition_offers_and_accepts_the_whitelisted_cross_module_primary(self):
        self.link_common_knowledge_question_to_political_node()
        self.add_occurrence("general_knowledge")
        repo = Repository(self.root, self.root / "data/index.sqlite3")
        self.assertEqual(repo.refresh().errors, ())
        training = TrainingService(self.root / "data/user-recognition.sqlite3")
        service = RecognitionService(repo, training, lambda _: True, rng=Random(11))
        offered = []
        for _ in range(4):
            view = service.next_prompt("general_knowledge", drafts=True)
            if view is None:
                break
            question, candidates, _ = service.pending
            offered.append(question["id"])
            if question["id"] == "Q-ORIGINAL-NA-000007":
                self.assertIn("PT-READ-01-001", [key for key, _ in candidates])
                choice = next(index for index, (key, _) in enumerate(candidates)
                              if key == question["primary_node_id"])
                result = service.submit(choice, "常识题对应政治理论考点", module="general_knowledge",
                                        drafts=True)
                self.assertTrue(result["correct"])
                self.assertEqual(result["module"], "general_knowledge")
                return
            service.discard()
        self.fail(f"跨模块主节点题目未进入辨型练习：{offered}")


if __name__ == "__main__":
    unittest.main()
