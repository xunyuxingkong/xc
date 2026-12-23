"""P0-05: active/paused/unavailable split; legacy records stay unknown."""
import json
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from xc.learning.timing import StageTimer, normalize_timing, row_timing
from xc.training import TrainingService
from tests.data.test_selection_session import CHOICE, SelectionSessionTests


class StageTimerTests(unittest.TestCase):
    def test_buckets_exclude_paused_and_unavailable_from_active(self):
        now = [0.0]
        timer = StageTimer(clock=lambda: now[0])
        now[0] = 2
        timer.pause()
        now[0] = 5            # paused 3s
        timer.mark_unavailable()
        now[0] = 9            # unavailable 4s (overlay over paused)
        timer.resume()        # takes effect once available again
        now[0] = 10           # unavailable +1s
        timer.mark_available()
        now[0] = 11           # active +1s
        snap = timer.snapshot()
        self.assertEqual((snap["active_ms"], snap["paused_ms"],
                          snap["unavailable_ms"]), (3000, 3000, 5000))
        self.assertEqual(timer.elapsed_ms, 3000)
        self.assertEqual(snap["timing_status"], "measured")

    def test_idempotent_transitions_and_unknown_normalization(self):
        now = [0.0]
        timer = StageTimer(clock=lambda: now[0])
        timer.pause(); timer.pause()
        now[0] = 1
        timer.resume(); timer.resume()
        timer.mark_available()  # no-op
        self.assertEqual(timer.snapshot()["paused_ms"], 1000)
        self.assertIsNone(normalize_timing(None))
        self.assertIsNone(normalize_timing({"timing_status": "unknown",
                                            "active_ms": 5, "paused_ms": 0,
                                            "unavailable_ms": 0}))
        self.assertIsNone(normalize_timing({"active_ms": 5}))  # partial=unknown
        with self.assertRaises(ValueError):
            normalize_timing({"active_ms": -1, "paused_ms": 0, "unavailable_ms": 0})
        self.assertEqual(row_timing({"active_ms": None, "paused_ms": 0,
                                     "unavailable_ms": 0})["timing_status"],
                         "unknown")


class LegacyTimingTests(unittest.TestCase):
    def test_old_database_gains_nullable_buckets_without_backfill(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "user.sqlite3"
            # closing(): sqlite3 connection context only commits,
            # it does not close -- Windows then locks the temp file.
            with closing(sqlite3.connect(database)) as conn, conn:
                conn.execute("""CREATE TABLE attempts (id TEXT PRIMARY KEY,
                    question_id TEXT NOT NULL, revision INTEGER NOT NULL,
                    snapshot TEXT NOT NULL, answer TEXT,
                    elapsed_ms INTEGER NOT NULL DEFAULT 0, correct INTEGER,
                    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    submitted_at TEXT)""")
                conn.execute("INSERT INTO attempts(id,question_id,revision,snapshot,elapsed_ms) "
                             "VALUES ('a1','Q-1',1,?,5000)",
                             (json.dumps({"id": "Q-1", "stem": "题面"}),))
            training = TrainingService(database)
            state = training.resume("a1")
            self.assertEqual(state["elapsed_ms"], 5000)  # legacy total kept
            self.assertEqual(state["timing"], {"active_ms": None, "paused_ms": None,
                                               "unavailable_ms": None,
                                               "timing_status": "unknown"})
            # Measured save: elapsed becomes active only.
            training.save_answer("a1", "C", 999999,
                                 timing={"active_ms": 6000, "paused_ms": 2000,
                                         "unavailable_ms": 1000})
            state = training.resume("a1")
            self.assertEqual(state["elapsed_ms"], 6000)
            self.assertEqual(state["timing"]["paused_ms"], 2000)
            # Legacy save advancing time invalidates the split to unknown.
            training.save_answer("a1", "C", 7000)
            state = training.resume("a1")
            self.assertEqual((state["elapsed_ms"], state["timing"]["timing_status"]),
                             (7000, "unknown"))


class SelectionTimingTests(SelectionSessionTests):
    def test_each_stage_split_persisted_and_reviewed(self):
        view = self.service.start(CHOICE, drafts=True)
        sid = view["session_id"]
        self.service.confirm_presented(sid)
        time.sleep(0.02)
        self.service.pause_timing(sid)
        time.sleep(0.03)
        self.service.resume_timing(sid)
        self.service.mark_unavailable(sid)
        time.sleep(0.03)
        self.service.mark_available(sid)
        row = self.service._row(sid)
        candidates = [tuple(i) for i in json.loads(row["candidate_nodes"])]
        correct = next(i for i, (nid, _) in enumerate(candidates)
                       if nid == row["reference_node_id"])
        self.service.submit_recognition(sid, correct, "依据", drafts=True)
        self.service.submit_selection(sid, "STR-A", "依据", drafts=True)
        review = self.service.submit_answer(
            sid, "C", 0, drafts=True,
            timing={"active_ms": 4000, "paused_ms": 500, "unavailable_ms": 250})
        timing = review["timing"]
        self.assertGreaterEqual(timing["recognition"]["paused_ms"], 20)
        self.assertGreaterEqual(timing["recognition"]["unavailable_ms"], 20)
        # Paused/unavailable are not folded into effective recognition time.
        self.assertLess(timing["recognition"]["active_ms"],
                        timing["recognition"]["paused_ms"]
                        + timing["recognition"]["unavailable_ms"] + 40)
        self.assertEqual(timing["selection"]["timing_status"], "measured")
        self.assertEqual(timing["solving"], {"active_ms": 4000, "paused_ms": 500,
                                             "unavailable_ms": 250,
                                             "timing_status": "measured"})
        with self.training._connection() as conn:
            elapsed = conn.execute("SELECT elapsed_ms FROM attempts").fetchone()[0]
        self.assertEqual(elapsed, 4000)

    def test_restart_loses_timer_stage_stays_unknown_not_fabricated(self):
        view = self.service.start(CHOICE, drafts=True)
        sid = view["session_id"]
        self.service.confirm_presented(sid)
        self.service._stage_timers.clear()  # simulate restart
        self.assertEqual(self.service.stage_timing(sid)["timing_status"], "unknown")
        self.service.submit_recognition(sid, 0, "依据", drafts=True)
        with self.training._connection() as conn:
            row = conn.execute("SELECT elapsed_ms,active_ms FROM recognition_events").fetchone()
        self.assertEqual((row[0], row[1]), (0, None))  # missing, not invented

    def test_short_practice_timing_split(self):
        view = self.service.start_short(CHOICE, "first_step", drafts=True)
        self.service.confirm_presented(view["short_id"])
        self.service.pause_timing(view["short_id"])
        time.sleep(0.03)
        self.service.resume_timing(view["short_id"])
        result = self.service.submit_short(view["short_id"], "STR-A", drafts=True)
        self.assertEqual(result["timing"]["timing_status"], "measured")
        self.assertGreaterEqual(result["timing"]["paused_ms"], 20)


if __name__ == "__main__":
    unittest.main()
