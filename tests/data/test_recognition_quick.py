"""A5-07: quick recognition outcomes, timing, continuous deferral."""
import time
import unittest

from tests.data.test_recognition_preview import RecognitionPreviewTests


class QuickRecognitionTests(RecognitionPreviewTests):
    def draw_preview(self, **kw):
        for _ in range(30):
            view = self.service.next_prompt("quantitative", drafts=True, preview=True, **kw)
            if view and view["preview"]:
                return view
            self.service.discard()
        self.fail("preview question not drawn")

    def correct_choice(self):
        pending, candidates, _ = self.service.pending
        return next(i for i, (k, _) in enumerate(candidates) if k == pending["primary_node_id"])

    def test_independent_records_confidence_and_hinted(self):
        self.draw_preview()
        result = self.service.submit(self.correct_choice(), "效率可加", module="quantitative",
                                     drafts=True, preview=True, confidence=3)
        self.assertEqual(result["confidence"], 3)
        self.assertTrue(result["hinted"])
        self.assertEqual(self.events(), 0)

    def test_continuous_defers_result(self):
        self.draw_preview(mode="continuous")
        result = self.service.submit(self.correct_choice(), "", module="quantitative",
                                     drafts=True, preview=True, confidence=2)
        self.assertTrue(result["deferred"])
        self.assertIsNone(result["correct"])
        self.assertIsNone(result["reference_title"])

    def test_skip_pause_abandon_no_event_no_attempt(self):
        self.draw_preview()
        self.service.pause()
        with self.assertRaises(ValueError):
            self.service.submit(0, "", module="quantitative", drafts=True, preview=True)
        self.service.resume()
        self.assertEqual(self.service.skip()["outcome"], "skipped")
        self.draw_preview()
        self.assertEqual(self.service.abandon()["outcome"], "abandoned")
        self.assertEqual(self.events(), 0)
        with self.training._connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM attempts").fetchone()[0], 0)

    def test_timeout_not_scored(self):
        self.draw_preview(timed=True, limit_s=0.01)
        time.sleep(0.02)
        result = self.service.submit(self.correct_choice(), "", module="quantitative",
                                     drafts=True, preview=True)
        self.assertEqual(result["outcome"], "timeout")
        self.assertIsNone(result["correct"])
        self.assertEqual(self.events(), 0)


if __name__ == "__main__":
    unittest.main()
