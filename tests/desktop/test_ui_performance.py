"""UI-thread blocking regressions, asserted by call counts and cache hits
rather than wall-clock timings.

Covered root causes:
- every Repository connect re-ran schema DDL; CREATE INDEX/TRIGGER takes a
  write lock, so UI queries froze behind the background refresh
  transaction;
- learning_snapshot re-parsed every payload on ordinary clicks;
- snapshot projections (nodes/exercises/reference rows) rescanned all
  entries per click;
- the 30s timer re-scanned the whole source tree on the UI thread;
- search boxes rebuilt panels per keystroke.
"""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from PySide6.QtWidgets import QApplication, QTreeWidget

from xc.learning.catalog import LearningCatalog, LearningSnapshot
from xc.learning.outline import populate
from xc.learning.scope import LearningScope
from xc.repository import Repository, canonical
from xc.source_watcher import SourceWatcher


class CountingConnection(sqlite3.Connection):
    statements = []

    def execute(self, sql, parameters=()):
        type(self).statements.append(sql)
        return super().execute(sql, parameters)


def seed_index(repo, revision=1, fingerprint="first"):
    conn = repo._connect()
    with conn:
        conn.executemany("INSERT OR REPLACE INTO metadata VALUES (?,?)", [
            ("revision", canonical(revision)),
            ("fingerprint", canonical(fingerprint)),
            ("taxonomy", canonical([])),
            ("redirects", canonical({})),
            ("root_id", canonical(repo._root_id)),
        ])
        node = {"meta": {"id": "N1", "title": "奇偶性", "module": "quantitative",
                         "status": "published", "aliases": [], "keywords": [],
                         "category_id": "C1", "model_id": "M1"},
                "body": "正文"}
        conn.execute("INSERT OR REPLACE INTO entries VALUES (?,?,?,?,?,?,?)",
                     ("node", "N1", "quantitative", "published", "奇偶性",
                      "奇偶性 正文", canonical(node)))
    conn.close()


class RepositoryConnectTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = Repository(self.root, self.root / "index.sqlite3")

    def test_repeat_connect_runs_no_schema_ddl(self):
        seed_index(self.repo)
        CountingConnection.statements = []
        real_connect = sqlite3.connect

        def counting_connect(*args, **kwargs):
            kwargs["factory"] = CountingConnection
            return real_connect(*args, **kwargs)

        with patch("xc.repository.sqlite3.connect", counting_connect):
            for _ in range(3):
                conn = self.repo._connect()
                conn.execute("SELECT count(*) FROM entries").fetchone()
                conn.close()
        ddl = [sql for sql in CountingConnection.statements
               if sql.lstrip().upper().startswith("CREATE")]
        self.assertEqual(ddl, [])

    def test_ui_query_not_blocked_by_refresh_write_transaction(self):
        # A background refresh holds BEGIN IMMEDIATE; a UI-thread read must
        # still complete. Before the fast path this blocked on CREATE
        # INDEX inside _connect until the 15s busy timeout.
        seed_index(self.repo)
        writer = sqlite3.connect(self.repo.database)
        self.addCleanup(writer.close)
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE metadata SET value=? WHERE key='revision'",
                       (canonical(1),))
        try:
            self.assertEqual(self.repo.get("node", "N1")["meta"]["title"], "奇偶性")
            self.assertEqual(self.repo.learning_snapshot()[0], 1)
        finally:
            writer.rollback()

    def test_learning_snapshot_cached_by_revision_and_fingerprint(self):
        seed_index(self.repo)
        first = self.repo.learning_snapshot()
        self.assertIs(first, self.repo.learning_snapshot())
        self.assertIs(first, self.repo.learning_snapshot())
        seed_index(self.repo, revision=2, fingerprint="second")
        refreshed = self.repo.learning_snapshot()
        self.assertIsNot(first, refreshed)
        self.assertEqual(refreshed[0], 2)
        self.assertIs(refreshed, self.repo.learning_snapshot())

    def test_catalog_reuses_snapshot_object_and_its_memo(self):
        seed_index(self.repo)
        catalog = LearningCatalog(self.repo)
        self.assertIs(catalog.snapshot(), catalog.snapshot())


class CountingList(list):
    def __init__(self, items):
        super().__init__(items)
        self.iterations = 0

    def __iter__(self):
        self.iterations += 1
        return super().__iter__()


def node_entry(nid, title="标题"):
    return {"meta": {"id": nid, "title": title, "module": "quantitative",
                     "status": "published", "aliases": [], "keywords": [],
                     "category_id": "C1", "model_id": "M1",
                     "formulas": [{"id": "F1", "name": "公式", "latex": "x"}],
                     "rules": []},
            "body": "正文"}


class SnapshotMemoTests(unittest.TestCase):
    def make_snapshot(self):
        nodes = CountingList([node_entry("N1")])
        questions = CountingList([{
            "id": "Q1", "module": "quantitative", "status": "published",
            "primary_node_id": "N1", "related_node_ids": [],
            "stem": "题干", "options": []}])
        taxonomy = [{"id": "quantitative", "categories": [
            {"id": "C1", "models": [{"id": "M1", "nodes": [
                {"id": "N1", "name": "标题", "status": "published"}]}]}]}]
        snapshot = LearningSnapshot(1, taxonomy,
                                    {"node": nodes, "question": questions})
        return snapshot, nodes, questions

    def test_projections_scan_entries_once_per_scope(self):
        snapshot, nodes, questions = self.make_snapshot()
        scope = LearningScope(module="quantitative")
        for _ in range(5):
            self.assertEqual(len(snapshot.nodes(scope)), 1)
            self.assertEqual(len(snapshot.exercises(scope)), 1)
            self.assertEqual(snapshot.reference_page(scope)["total"], 1)
            self.assertEqual(snapshot.node("N1", scope)["meta"]["id"], "N1")
        self.assertEqual(nodes.iterations, 1)
        self.assertEqual(questions.iterations, 1)

    def test_search_text_built_once_per_node(self):
        snapshot, _, _ = self.make_snapshot()
        node = snapshot.nodes(LearningScope(module="quantitative"))[0]
        self.assertIs(snapshot.node_search_text(node),
                      snapshot.node_search_text(node))
        self.assertIn("正文", snapshot.node_search_text(node))


class WatcherAndTimerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_paths_scan_semantics_without_os_walk(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            (root / "knowledge/private").mkdir(parents=True)
            (root / "knowledge/assets").mkdir(parents=True)
            (root / "knowledge/.hidden").mkdir()
            (root / "questions").mkdir()
            (root / "schemas").mkdir()
            (root / "knowledge/note.md").write_text("x", encoding="utf-8")
            (root / "knowledge/skip.txt").write_text("x", encoding="utf-8")
            (root / "knowledge/private/secret.md").write_text("x", encoding="utf-8")
            (root / "knowledge/.hidden/secret.md").write_text("x", encoding="utf-8")
            (root / "knowledge/assets/pic.png").write_bytes(b"x")
            (root / "schemas/s.json").write_text("{}", encoding="utf-8")
            watcher = SourceWatcher(root)
            self.addCleanup(watcher.deleteLater)
            with patch("os.walk", side_effect=AssertionError("os.walk 回归")):
                paths = watcher._paths()
            self.assertIn(str(root / "knowledge/note.md"), paths)
            self.assertIn(str(root / "knowledge/assets/pic.png"), paths)
            self.assertIn(str(root / "schemas/s.json"), paths)
            self.assertNotIn(str(root / "knowledge/skip.txt"), paths)
            self.assertNotIn(str(root / "knowledge/private/secret.md"), paths)
            self.assertNotIn(str(root / "knowledge/.hidden/secret.md"), paths)
            self.assertNotIn(str(root / "knowledge/private"), paths)

    def test_periodic_rearm_is_throttled_but_refresh_is_not(self):
        from xc.desktop import MainWindow

        window = SimpleNamespace(watcher=MagicMock(), refresh=MagicMock())
        for _ in range(MainWindow.REARM_EVERY_TICKS):
            MainWindow.refresh_sources(window)
        self.assertEqual(window.refresh.call_count, MainWindow.REARM_EVERY_TICKS)
        self.assertEqual(window.watcher.rearm.call_count, 1)
        for _ in range(MainWindow.REARM_EVERY_TICKS):
            MainWindow.refresh_sources(window)
        self.assertEqual(window.watcher.rearm.call_count, 2)


class SearchDebounceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_graph_search_debounced(self):
        from xc.graph_panel import GraphPanel

        repo = SimpleNamespace(search=lambda *a, **k: [], get=lambda *a, **k: None)
        panel = GraphPanel(repo, lambda: "quantitative", lambda: False,
                           lambda *_: None)
        self.addCleanup(panel.deleteLater)
        panel.reload = MagicMock()
        for text in ("奇", "奇偶", "奇偶性"):
            panel.search.setText(text)
        panel.reload.assert_not_called()
        panel._search_timer.timeout.emit()
        panel.reload.assert_called_once_with()

    def test_reference_search_debounced_but_filters_immediate(self):
        from xc.reference_panel import ReferencePanel

        repo = SimpleNamespace(
            learning_snapshot=lambda: (1, [], {}, {}),
            root=Path(tempfile.gettempdir()))
        training = SimpleNamespace(favorite_reference_ids=lambda: [])
        panel = ReferencePanel(repo, lambda: "quantitative", lambda: False,
                               lambda *_: None, training)
        self.addCleanup(panel.deleteLater)
        panel.reload = MagicMock()
        for text in ("公", "公式"):
            panel.search.setText(text)
        panel.reload.assert_not_called()
        panel._search_timer.timeout.emit()
        panel.reload.assert_called_once_with()
        panel.reload.reset_mock()
        panel.kind.setCurrentIndex(1)
        panel.reload.assert_called_once_with()

    def test_candidate_node_explains_why_it_is_disabled(self):
        tree = QTreeWidget()
        self.addCleanup(tree.deleteLater)
        taxonomy = [{"id": "quantitative", "name": "数量关系", "categories": [
            {"id": "C1", "name": "基础", "models": [{"id": "M1", "name": "数论", "nodes": [
                {"id": "N-CAND", "name": "奇偶性", "status": "candidate"}]}]}]}]
        snapshot = LearningSnapshot(1, taxonomy, {})
        populate(tree, snapshot,
                 LearningScope(module="quantitative", drafts=True), {}, False, False)
        found = []

        def walk(item):
            found.append(item)
            for index in range(item.childCount()):
                walk(item.child(index))

        for index in range(tree.topLevelItemCount()):
            walk(tree.topLevelItem(index))
        candidate = next(item for item in found if "奇偶性" in item.text(0))
        self.assertTrue(candidate.isDisabled())
        self.assertIn("尚无可读教材内容", candidate.toolTip(0))


if __name__ == "__main__":
    unittest.main()


class DebouncerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_keystrokes_coalesce_into_one_reload(self):
        from PySide6.QtWidgets import QLineEdit

        from xc.ui_common import Debouncer

        calls = []
        host = QLineEdit()
        self.addCleanup(host.deleteLater)
        debounce = Debouncer(host, lambda: calls.append(host.text()))
        host.textChanged.connect(debounce.schedule)
        for text in ("奇", "奇偶", "奇偶性"):
            host.setText(text)
        self.assertEqual(calls, [])
        debounce.timer.timeout.emit()
        self.assertEqual(calls, ["奇偶性"])


class LockedSetCacheTests(unittest.TestCase):
    def test_snapshot_parsed_once_and_unlock_on_submit(self):
        import json as json_module
        import time as time_module

        from xc.exams import ExamService
        from xc.training import TrainingService

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            training = TrainingService(root / "user.sqlite3")
            repo = SimpleNamespace(
                get=lambda *a, **k: None,
                partition_entries_for=lambda _id: [])
            service = ExamService(training, repo)
            snapshot = {"items": [{"id": "Q1", "content_hash": "h1"}]}
            with training._connection() as conn:
                conn.execute(
                    "INSERT INTO exams VALUES (?,?,?,?,?,NULL)",
                    ("E1", "P1", json_module.dumps(snapshot),
                     int(time_module.time()), int(time_module.time()) + 3600))
            self.assertTrue(service.question_locked("Q1"))
            self.assertTrue(service.question_locked(
                {"id": "Q2", "content_hash": "h1"}))
            self.assertFalse(service.question_locked("Q3"))
            cache = service._locked_cache
            for _ in range(50):
                service.question_locked("Q3")
            self.assertIs(service._locked_cache, cache)
            with training._connection() as conn:
                conn.execute("UPDATE exams SET submitted=? WHERE id='E1'",
                             (int(time_module.time()),))
            self.assertFalse(service.question_locked("Q1"))


class LazySwitchViewTests(unittest.TestCase):
    def test_switch_view_reloads_only_current_panel(self):
        from xc.desktop import MainWindow

        panels = {name: MagicMock() for name in (
            "home", "workbench", "question_bank", "drill_panel",
            "recognition_panel", "method_panel", "practice", "exam",
            "learning", "review", "settings_panel")}
        for panel in panels.values():
            panel.reload = MagicMock()
        panels["workbench"].refresh = MagicMock()
        window = SimpleNamespace(
            settings=MagicMock(), module=MagicMock(),
            tabs=MagicMock(), _dirty_panels=set(), **panels)
        window._panel_reloaders = lambda: MainWindow._panel_reloaders(window)
        window.module.currentData.return_value = "verbal"
        window.tabs.currentWidget.return_value = panels["home"]
        MainWindow.switch_view(window)
        panels["home"].reload.assert_called_once_with()
        for name, panel in panels.items():
            if name != "home":
                panel.reload.assert_not_called()
        panels["workbench"].refresh.assert_not_called()
        self.assertEqual(len(window._dirty_panels), len(panels) - 1)
        self.assertNotIn(panels["home"], window._dirty_panels)


class ExamTickTests(unittest.TestCase):
    def test_tick_counts_down_locally_without_service_state(self):
        import time as time_module

        from xc.exam_panel import ExamPanel

        panel = SimpleNamespace(
            session="E1", current_index=0,
            state={"submitted": False, "remaining": 600,
                   "section_remaining": None, "active_module": None,
                   "deadline": int(time_module.time()) + 600,
                   "section_deadlines": []},
            service=SimpleNamespace(
                state=MagicMock(side_effect=AssertionError("state() called"))),
            load=MagicMock(), update_clock=MagicMock())
        ExamPanel.tick(panel)
        panel.load.assert_not_called()
        panel.update_clock.assert_called_once_with()
        self.assertTrue(590 <= panel.state["remaining"] <= 600)


class AnalyticsAndPoolCacheTests(unittest.TestCase):
    def test_exam_frequency_cached_per_index_stamp(self):
        from xc.learning.analytics import LearningAnalytics

        paper = {"id": "P1", "exam_year": 2025, "region_code": "CN",
                  "variant_normalized": "v", "expected_slots": 1}
        slot = {"question": {"id": "Q1", "module": "verbal", "revision": 1,
                             "primary_node_id": "N1", "related_node_ids": []}}
        repo = SimpleNamespace(
            search=MagicMock(return_value=[paper]),
            paper_slots=MagicMock(return_value={"slots": [slot]}),
            question_strategies_many=MagicMock(return_value={"Q1": []}),
            index_stamp=lambda: (7, "fp"), revision=lambda: 7)
        analytics = LearningAnalytics(repo, SimpleNamespace())
        first = analytics.exam_frequency(module="verbal", drafts=True)
        second = analytics.exam_frequency(module="verbal", drafts=True)
        self.assertEqual(first, second)
        self.assertIsNot(first, second)
        repo.search.assert_called_once()
        repo.question_strategies_many.assert_called_once()

    def test_pool_options_cached_per_index_stamp(self):
        from xc.learning.recognition import RecognitionService

        repo = SimpleNamespace(
            search=MagicMock(return_value=[]),
            index_stamp=lambda: (3, "fp"))
        service = RecognitionService(repo, SimpleNamespace(), lambda _id: True)
        self.assertEqual(service.pool_options("verbal", drafts=True), ())
        self.assertEqual(service.pool_options("verbal", drafts=True), ())
        repo.search.assert_called_once()

    def test_source_digests_rehash_only_changed_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "knowledge/methods").mkdir(parents=True)
            (root / "schemas").mkdir()
            (root / "questions/assets").mkdir(parents=True)
            for name in ("taxonomy.yaml", "redirects.yaml", "sources.yaml"):
                (root / "knowledge" / name).write_text("x", encoding="utf-8")
            repo = Repository(root, root / "index.sqlite3")
            first = repo.source_digests()
            cache_size = len(repo._digest_cache)
            self.assertGreater(cache_size, 0)
            second = repo.source_digests()
            self.assertEqual(first, second)
            self.assertEqual(len(repo._digest_cache), cache_size)
            target = root / "knowledge/taxonomy.yaml"
            target.write_text("changed-content", encoding="utf-8")
            third = repo.source_digests()
            self.assertNotEqual(first[target], third[target])
            # Same-size edit with mtime restored must still rehash
            # (ctime in the cache key cannot be forged via utime).
            import os
            before = target.stat()
            target.write_text("changed-contenX", encoding="utf-8")
            os.utime(target, ns=(before.st_atime_ns, before.st_mtime_ns))
            fourth = repo.source_digests()
            self.assertNotEqual(third[target], fourth[target])
