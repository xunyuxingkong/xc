"""D3 题集：按卷/题位/知识/套路创建、冻结、跳过、续做与回学。"""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from scripts.catalog import ROOT
from xc.drills import DrillService
from xc.repository import Repository
from xc.training import TrainingService

from tests.data.test_d1_contract import occurrence, paper, strategy, strategy_link


class DrillFixture(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for name in ("schemas", "questions", "knowledge"):
            shutil.copytree(ROOT / name, self.root / name,
                            ignore=shutil.ignore_patterns(".obsidian", ".trash", "private"))
        self.write_jsonl("questions/paper/d3-demo.jsonl", [paper()])
        self.write_jsonl("questions/occurrence/d3-demo.jsonl", [
            occurrence(),
            occurrence(id="OCC-D1-DEMO-001-002", slot_key="S002", ordinal=2, source_number="2",
                       question_id=None, question_revision=None, completeness="missing",
                       reason="来源未收录本题", option_key_map=None, answer_in_paper=None),
            occurrence(id="OCC-D1-DEMO-001-003", slot_key="S003", ordinal=3, source_number="3",
                       question_id="Q-ORIGINAL-NA-000001", completeness="incomplete",
                       reason="缺图", option_key_map=None, answer_in_paper=None),
        ])
        self.write_jsonl("questions/strategy_links/d3-demo.jsonl", [strategy_link()])
        self.write_yaml("knowledge/learning/strategies/STR-D1-ENG-LCM.yaml", strategy())
        self.repo = Repository(self.root, self.root / "data/index.sqlite3")
        status = self.repo.refresh(full=True)
        self.assertEqual(status.errors, ())
        self.training = TrainingService(self.root / "user.sqlite3")
        self.drills = DrillService(self.training, self.repo)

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
                    for key, value in changes.items():
                        if value is None:
                            item.pop(key, None)
                        else:
                            item[key] = value
                    lines[index] = json.dumps(item, ensure_ascii=False)
                    changed = True
            if changed:
                path.write_text("\n".join(lines) + "\n", encoding="utf-8")


class PaperDrillTests(DrillFixture):
    def test_paper_drill_keeps_order_missing_slots_and_reasons(self):
        drill = self.drills.create_from_paper("PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(drill["total"], 3)
        self.assertEqual([item["source_number"] for item in drill["items"]], ["1", "2", "3"])
        self.assertEqual([item["gradable"] for item in drill["items"]], [1, 0, 0])
        self.assertEqual(drill["items"][1]["state"], "skipped")
        self.assertIn("来源未收录本题", drill["items"][1]["skip_reason"])
        self.assertIn("缺图", drill["items"][2]["skip_reason"])

    def test_missing_slot_never_becomes_a_question(self):
        drill = self.drills.create_from_paper("PAPER-D1-DEMO-001", drafts=True)
        self.assertIsNone(drill["items"][1]["question_id"])
        self.assertEqual(drill["position"], 1)

    def test_two_slots_of_one_question_stay_two_positions(self):
        self.write_jsonl("questions/paper/d3-repeat.jsonl", [
            paper(id="PAPER-D1-DEMO-009", question_ids=["Q-ORIGINAL-NA-000011"],
                  sequence=["Q-ORIGINAL-NA-000011"], expected_slots=2, observed_slots=2)])
        self.write_jsonl("questions/occurrence/d3-repeat.jsonl", [
            occurrence(id="OCC-D1-DEMO-009-001", paper_id="PAPER-D1-DEMO-009", slot_key="S001",
                       ordinal=1, source_number="1", question_id="Q-ORIGINAL-NA-000011"),
            occurrence(id="OCC-D1-DEMO-009-002", paper_id="PAPER-D1-DEMO-009", slot_key="S002",
                       ordinal=2, source_number="2", question_id="Q-ORIGINAL-NA-000011")])
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        drill = self.drills.create_from_paper("PAPER-D1-DEMO-009", drafts=True)
        self.assertEqual([item["question_id"] for item in drill["items"]],
                         ["Q-ORIGINAL-NA-000011", "Q-ORIGINAL-NA-000011"])
        self.assertEqual(len(drill["items"]), 2)

    def test_partial_paper_is_labelled_as_an_excerpt(self):
        drill = self.drills.create_from_paper("PAPER-D1-DEMO-001", drafts=True)
        self.assertEqual(drill["source_kind"], "paper_excerpt")
        self.assertIn("节选", drill["title"])
        complete = paper(id="PAPER-D1-DEMO-002", completeness="complete",
                         question_ids=["Q-ORIGINAL-NA-000011"],
                         sequence=["Q-ORIGINAL-NA-000011"],
                         expected_slots=1, observed_slots=1)
        self.write_jsonl("questions/paper/d3-complete.jsonl", [complete])
        self.write_jsonl("questions/occurrence/d3-complete.jsonl", [
            occurrence(id="OCC-D1-DEMO-002-001", paper_id="PAPER-D1-DEMO-002")])
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        other = self.drills.create_from_paper("PAPER-D1-DEMO-002", drafts=True)
        self.assertEqual(other["source_kind"], "paper")
        self.assertNotIn("节选", other["title"])

    def test_paper_without_slots_cannot_become_a_drill(self):
        self.write_jsonl("questions/paper/d3-empty.jsonl", [
            paper(id="PAPER-D1-DEMO-003", question_ids=["Q-ORIGINAL-NA-000011"],
                  sequence=["Q-ORIGINAL-NA-000011"], expected_slots=1, observed_slots=1)])
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        with self.assertRaises(ValueError) as caught:
            self.drills.create_from_paper("PAPER-D1-DEMO-003", drafts=True)
        self.assertIn("没有登记题位", str(caught.exception))

    def test_disputed_question_is_kept_but_never_scored(self):
        self.write_jsonl("questions/paper/d3-disputed.jsonl", [
            paper(id="PAPER-D1-DEMO-004",
                  question_ids=["Q-ORIGINAL-NA-000009"], sequence=["Q-ORIGINAL-NA-000009"],
                  expected_slots=1, observed_slots=1, completeness="complete")])
        self.write_jsonl("questions/occurrence/d3-disputed.jsonl", [
            occurrence(id="OCC-D1-DEMO-004-001", paper_id="PAPER-D1-DEMO-004",
                       module="logical_reasoning", question_id="Q-ORIGINAL-NA-000009",
                       option_key_map={"A": "A", "B": "B", "C": "C"}, answer_in_paper=["A"])])
        self.edit_question("Q-ORIGINAL-NA-000009", answer_status="unknown", correct_answer=[],
                           answer_dispute_reason="来源未给出答案")
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        drill = self.drills.create_from_paper("PAPER-D1-DEMO-004", drafts=True)
        item = drill["items"][0]
        self.assertEqual(item["gradable"], 0)
        self.assertEqual(item["skip_reason"], "答案待补，不可计分")
        self.assertEqual(drill["items"][0]["state"], "skipped")
        with self.assertRaises(ValueError):
            self.drills.record(drill["id"], 1, "attempt-x", True)


class ProgressTests(DrillFixture):
    def setUp(self):
        super().setUp()
        self.drill = self.drills.create_from_paper("PAPER-D1-DEMO-001", drafts=True)
        self.set_id = self.drill["id"]

    def test_resume_points_at_the_first_pending_slot(self):
        state = self.drills.state(self.set_id)
        self.assertEqual(state["position"], 1)
        self.assertEqual(state["answered"], 0)
        self.assertEqual(state["skipped"], 2)
        self.assertFalse(state["finished"])

    def test_recording_an_attempt_advances_and_finishes(self):
        attempt = self.training.start(self.repo.get("question", "Q-ORIGINAL-NA-000011", drafts=True))
        self.training.save_answer(attempt, "C", 100)
        self.assertTrue(self.training.submit(attempt)["correct"])
        state = self.drills.record(self.set_id, 1, attempt, True)
        self.assertEqual((state["answered"], state["correct"], state["position"]), (1, 1, None))
        self.assertTrue(state["finished"])
        self.assertEqual(self.drills.sets()[0]["total"], 3)

    def test_skipping_a_pending_slot_records_the_reason(self):
        state = self.drills.skip(self.set_id, 1, "先跳过这道")
        self.assertEqual(state["items"][0]["state"], "skipped")
        self.assertEqual(state["items"][0]["skip_reason"], "先跳过这道")
        self.assertTrue(state["finished"])
        self.assertEqual(state["answered"], 0)
        with self.assertRaises(ValueError):
            self.drills.skip(self.set_id, 1)

    def test_skipped_slot_cannot_be_scored(self):
        self.drills.skip(self.set_id, 1)
        with self.assertRaises(ValueError) as caught:
            self.drills.record(self.set_id, 1, "attempt-x", True)
        self.assertIn("跳过的题位", str(caught.exception))

    def test_current_reports_a_revision_drift_instead_of_silently_upgrading(self):
        self.edit_question("Q-ORIGINAL-NA-000011", revision=2)
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        current = self.drills.current(self.set_id)
        self.assertTrue(current["revision_drift"])
        self.assertEqual(current["item"]["question_revision"], 1)
        self.assertEqual(current["question"]["id"], "Q-ORIGINAL-NA-000011")

    def test_back_to_study_reads_the_node_without_changing_progress(self):
        note = self.drills.back_to_study(self.set_id, 1)
        self.assertEqual(note["node_id"], "QR-CMB-02-001")
        self.assertTrue(note["title"])
        self.assertEqual(self.drills.state(self.set_id)["answered"], 0)


class SourceDrillTests(DrillFixture):
    def test_node_drill_puts_the_primary_question_first(self):
        drill = self.drills.create_from_node("QR-CMB-02-001", drafts=True)
        self.assertEqual(drill["source_kind"], "node")
        self.assertIn("QR-CMB-02-001", drill["source_id"])
        ids = [item["question_id"] for item in drill["items"]]
        self.assertEqual(ids[0], "Q-ORIGINAL-NA-000011")
        self.assertEqual(len(ids), len(set(ids)))

    def test_node_without_questions_refuses_to_create(self):
        with self.assertRaises(ValueError) as caught:
            self.drills.create_from_node("QR-ECO-01-001", drafts=True)
        self.assertIn("没有可用题目", str(caught.exception))

    def test_strategy_drill_uses_only_verified_applications(self):
        drill = self.drills.create_from_strategy("STR-D1-ENG-LCM", drafts=True)
        self.assertEqual(drill["source_kind"], "strategy")
        self.assertEqual([item["question_id"] for item in drill["items"]], ["Q-ORIGINAL-NA-000001"])

    def test_rejected_link_is_not_drilled_as_a_worked_example(self):
        self.write_jsonl("questions/strategy_links/d3-rejected.jsonl", [
            strategy_link(id="QSL-D1-DEMO-002", question_id="Q-ORIGINAL-NA-000011",
                          role="rejected", applicability="inapplicable",
                          matched_conditions=[], evidence={"kind": "manual_review"})])
        self.assertEqual(self.repo.refresh(full=True).errors, ())
        drill = self.drills.create_from_strategy("STR-D1-ENG-LCM", drafts=True)
        self.assertEqual([item["question_id"] for item in drill["items"]], ["Q-ORIGINAL-NA-000001"])

    def test_single_occurrence_drill_names_its_paper_and_number(self):
        drill = self.drills.create_from_occurrence("OCC-D1-DEMO-001-001", drafts=True)
        self.assertEqual(drill["source_kind"], "occurrence")
        self.assertIn("来源序号 1（原卷题号未知）", drill["title"])

    def test_occurrence_without_a_question_refuses(self):
        with self.assertRaises(ValueError):
            self.drills.create_from_occurrence("OCC-D1-DEMO-001-002", drafts=True)


if __name__ == "__main__":
    unittest.main()
