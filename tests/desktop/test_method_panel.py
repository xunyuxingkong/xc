"""Exercise the same-method practice tab against a disposable knowledge and user database."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from PySide6.QtCore import QThreadPool
from PySide6.QtWidgets import QApplication

from scripts.catalog import ROOT
from tests.data.test_d1_fixture import analysis, strategy, strategy_link, variation
from xc.desktop import MainWindow

STRATEGY = "STR-D1-FX-ENG"
CHOICE = "Q-ORIGINAL-NA-000011"
CALCULATION = "Q-ORIGINAL-NA-000001"


class MethodPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        for name in ("knowledge", "questions", "schemas"):
            shutil.copytree(ROOT / name, root / name,
                            ignore=shutil.ignore_patterns(".obsidian", "private", ".trash"))
        links = root / "questions/strategy_links/method-practice.jsonl"
        links.parent.mkdir(parents=True, exist_ok=True)
        links.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in [
            strategy_link("QSL-MP-001", CHOICE),
            strategy_link("QSL-MP-002", CALCULATION, role="alternative"),
        ]), encoding="utf-8")
        analyses = root / "questions/analyses/method-practice.jsonl"
        analyses.parent.mkdir(parents=True, exist_ok=True)
        analyses.write_text(json.dumps(analysis("ANA-MP-001", "SOL-MP-STD", "standard", question_id=CHOICE),
                                      ensure_ascii=False) + "\n", encoding="utf-8")
        for relative, item in (("knowledge/learning/strategies/STR-D1-FX-ENG.yaml", strategy()),
                               ("knowledge/learning/variations/VAR-D1-FX-001.yaml", variation())):
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(yaml.safe_dump(item, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.window = MainWindow(root, root / "test-data")
        self.addCleanup(self.close_window)
        self.window.show()
        self.assertTrue(QThreadPool.globalInstance().waitForDone(15000))
        self.app.processEvents()
        self.window.set_module("quantitative")
        self.panel = self.window.method_panel
        self.window.tabs.setCurrentWidget(self.panel)

    def close_window(self):
        QThreadPool.globalInstance().waitForDone(15000)
        self.app.processEvents()
        self.window.close()
        self.app.processEvents()

    def answer(self):
        question = self.window.repo.get("question", self.panel.view["question"]["id"], drafts=True)
        if question["question_type"] == "calculation":
            return question["grading"]["answers"][0] if question.get("grading") else next(
                option["text"] for option in question["options"] if option["key"] in question["correct_answer"])
        return question["correct_answer"][0]

    def test_published_view_shows_no_strategy_and_drafts_offer_one(self):
        self.panel.start_button.click()
        self.assertFalse(self.panel.start_button.isEnabled())
        self.assertIn("还没有经过验证的套路", self.panel.status.text())
        self.window.drafts.setChecked(True)
        self.assertEqual(self.panel.strategy_choice.currentData(), STRATEGY)
        self.panel.start_button.click()
        self.assertTrue(self.panel.face.isVisible())
        self.assertTrue(self.panel.selection_row.isVisible())
        self.assertNotIn("correct_answer", self.panel.view["question"])

    def test_solution_must_be_chosen_before_answering(self):
        self.window.drafts.setChecked(True)
        self.panel.start_button.click()
        self.panel.begin_button.click()
        self.assertIn("请先选择你用的解法", self.panel.status.text())
        self.assertTrue(self.panel.answer_box.isHidden())
        self.panel.solution_choice.setCurrentIndex(0)
        self.panel.begin_button.click()
        self.assertTrue(self.panel.answer_box.isVisible())
        self.assertIsNotNone(self.panel.attempt)

    def test_hint_then_answer_records_hints_and_separates_independent_answers(self):
        self.window.drafts.setChecked(True)
        self.panel.start_button.click()
        self.panel.solution_choice.setCurrentIndex(0)
        self.panel.begin_button.click()
        attempt = self.panel.attempt
        self.panel.hint_button.click()
        self.assertIn("提示 1", self.panel.hint_view.text())
        self.assertEqual(self.window.practice.training.attempt_context(attempt)["hint_count"], 1)
        answer = self.answer()
        if self.panel.view["question"]["question_type"] == "calculation":
            self.panel.inputs[0].setText(answer)
        else:
            next(button for button in self.panel.choices.buttons()
                 if button.property("answer") == answer).setChecked(True)
        self.panel.submit_button.click()
        context = self.window.practice.training.attempt_context(attempt)
        self.assertEqual(context["hint_count"], 1)
        self.assertEqual(context["independent_answer"], 0)
        self.assertTrue(self.panel.result_view.isVisible())
        self.assertIn("提示后作答", self.panel.result_view.source)
        self.assertTrue(self.panel.next_button.isVisible())

    def test_selection_flow_defers_recognition_and_short_finish(self):
        # P0-3: recognition correctness must not hint selection; selection
        # feedback does not auto-start solving; first-step-only ends with
        # no attempt.
        self.window.drafts.setChecked(True)
        self.panel.selection_button.click()
        self.assertEqual(self.panel.session_stage, "recognition")
        self.panel.solution_choice.setCurrentIndex(0)
        self.panel.begin_button.click()
        self.assertEqual(self.panel.session_stage, "selection")
        self.assertNotIn("命中", self.panel.status.text())
        self.panel.solution_choice.setCurrentIndex(0)
        self.panel.begin_button.click()
        self.assertEqual(self.panel.session_stage, "selection_feedback")
        self.assertIsNone(self.panel.attempt)
        self.assertTrue(self.panel.finish_short_button.isVisible())
        self.panel.finish_short_button.click()
        self.assertEqual(self.panel.session_stage, "completed")
        self.assertTrue(self.panel.result_view.isVisible())
        with self.window.practice.training._connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)

    def test_open_question_is_cleared_if_it_enters_an_active_exam(self):
        self.window.drafts.setChecked(True)
        self.panel.start_button.click()
        identifier = self.panel.view["question"]["id"]
        self.window.tabs.setCurrentWidget(self.window.exam)
        with patch.object(self.window.exam.service, "active_question", side_effect=lambda key: key == identifier):
            self.window.tabs.setCurrentWidget(self.panel)
        self.assertTrue(self.panel.face.isHidden())
        self.assertIn("尚未交卷", self.panel.status.text())


if __name__ == "__main__":
    unittest.main()
