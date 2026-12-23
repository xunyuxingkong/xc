"""Step 5: panel old-cache clearing (selection review / recognition)."""
import unittest

from PySide6.QtWidgets import QApplication

from xc.method_panel import MethodPanel
from xc.recognition_panel import RecognitionPanel


class _Stub:
    pending = None

    def latest_unfinished(self, module, drafts):
        return None

    def pending_is_locked(self):
        return False

    def discard(self):
        pass

    def strategies(self, module, drafts):
        return []

    def session_is_locked(self, session_id):
        return True

    def short_is_locked(self, short_id):
        return False

    def question_is_locked(self, question_id):
        return True


class PanelCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_method_show_idle_clears_review_cache(self):
        panel = MethodPanel(_Stub(), lambda: "quantitative", lambda: True,
                            lambda node: None, selection_service=_Stub())
        panel.session_id = "s1"
        panel.session_stage = "completed"
        panel.pending_feedback = "选法状态：accepted"
        panel.feedback_shown = True
        panel.unseen_session = True
        panel.result_view.markdown("复盘解析")
        panel.extra.setText("反例")
        panel.hint_view.setText("提示")
        panel.rationale.setText("依据")
        panel.solution_choice.addItem("第一步", "STR-A")
        panel.show_idle("重新选题")
        self.assertIsNone(panel.session_id)
        self.assertEqual(panel.pending_feedback, "")
        self.assertFalse(panel.feedback_shown)
        self.assertFalse(panel.unseen_session)
        self.assertEqual(panel.result_view.source, "")
        self.assertEqual(panel.extra.text(), "")
        self.assertEqual(panel.hint_view.text(), "")
        self.assertEqual(panel.rationale.text(), "")
        self.assertEqual(panel.solution_choice.count(), 0)
        panel.deleteLater()

    def test_method_reload_clears_locked_selection_review(self):
        panel = MethodPanel(_Stub(), lambda: "quantitative", lambda: True,
                            lambda node: None, selection_service=_Stub())
        panel.context = ("quantitative", True)
        panel.session_id = "s1"
        panel.result_view.markdown("复盘解析")
        panel.reload()
        self.assertIsNone(panel.session_id)
        self.assertEqual(panel.result_view.source, "")
        self.assertIn("尚未交卷", panel.status.text())
        panel.deleteLater()

    def test_recognition_reload_clears_locked_preview(self):
        panel = RecognitionPanel(_Stub(), lambda: "quantitative",
                                 lambda: True, lambda *a, **k: None)
        panel.context = ("quantitative", True, True)
        panel.preview_toggle.setChecked(True)
        panel.result = {"question_id": "Q1", "preview": True}
        panel.event_id = "preview-1"
        panel.status.setText("【预览】候选分类：某考点")
        panel.choice.addItems(["甲", "乙"])
        panel.rationale.setText("依据")
        panel.reload()
        self.assertIsNone(panel.result)
        self.assertNotIn("候选分类", panel.status.text())
        self.assertEqual(panel.choice.count(), 0)
        self.assertEqual(panel.rationale.text(), "")
        panel.deleteLater()


if __name__ == "__main__":
    unittest.main()
