"""Theme and diagram/plot checks independent of the private data root."""
import unittest
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication, QMainWindow
from xc import theme
from xc.graph_panel import GraphPanel, relationship_positions, ROW_GAP, NODE_HEIGHT
from xc.nav_rail import NavRail
from xc.learning.relationships import relationships
from xc.learning.scope import LearningScope
from xc.trend_chart import count_axis, date_labels, TrendChart


class VisualSystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.prior_dark = self.app.property("xcDark")
        self.prior_background = self.app.property("xcBackground")

    def tearDown(self):
        self.app.setProperty("xcDark", self.prior_dark)
        self.app.setProperty("xcBackground", self.prior_background)

    def test_contrast_and_stylesheet(self):
        for name in theme.BACKGROUNDS:
            with self.subTest(background=name):
                self.app.setProperty("xcBackground", name)
                self.check_palette()

    def check_palette(self):
        for dark in (False, True):
            values = theme.tokens(dark)
            for first, second in (("text", "surface"), ("text", "window"),
                                  ("text_muted", "surface"), ("text_subtle", "surface"),
                                  ("primary", "surface"), ("on_primary", "primary"),
                                  ("rail_text", "rail"), ("rail_text_active", "rail_active")):
                self.assertGreaterEqual(theme.contrast(values[first], values[second]), 4.5,
                                        (dark, first, second))
            self.assertNotIn("$", theme.stylesheet(dark))

    def test_background_fallback_and_distinct_colors(self):
        colors = set()
        for name in theme.BACKGROUNDS:
            self.app.setProperty("xcBackground", name)
            colors.update(theme.tokens(dark)["window"] for dark in (True, False))
        self.assertEqual(len(colors), 2 * len(theme.BACKGROUNDS))
        self.app.setProperty("xcBackground", "unknown")
        self.assertEqual(theme.tokens(True), theme.DARK)
        self.assertEqual(theme.tokens(False), theme.LIGHT)

    def test_window_seal_follows_theme_at_multiple_scales(self):
        window = QMainWindow()
        self.addCleanup(window.deleteLater)
        for dark in (True, False, True):
            theme.apply_window_frame(window, dark)
            for size in (16, 24, 32, 48):
                image = window.windowIcon().pixmap(size).toImage()
                self.assertFalse(image.isNull())
                self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
                self.assertEqual(image.pixelColor(image.width() // 2, 1).name(),
                                 theme.tokens(dark)["primary"].lower())

    def test_navigation_preserves_indices_and_single_active_state(self):
        names = ["学习首页", "知识学习", "题库", "题集", "辨型练习", "同法练习",
                 "专项训练", "模拟考试", "复习与分析", "内容审核", "系统设置"]
        rail = NavRail(names)
        received = []
        rail.selected.connect(received.append)
        for index in (0, 4, 5, 8, 2, 7):
            rail.buttons[index].click()
            self.assertEqual(received[-1], index)
            self.assertEqual([key for key, btn in rail.buttons.items() if btn.isChecked()], [index])
        rail.set_current(1)
        self.assertTrue(rail.buttons[1].isChecked())
        rail.deleteLater()

    def test_dense_graph_nonoverlapping_and_stable(self):
        rows = [(str(i), i % 3 == 0) for i in range(GraphPanel.LIMIT)]
        layout = relationship_positions(rows)
        self.assertEqual(layout, relationship_positions(rows))
        self.assertEqual(len(layout), len(rows))
        for key, incoming in rows:
            self.assertEqual(layout[key][0] < 0, incoming)
        for side in (-1, 1):
            ys = sorted(y for x, y in layout.values() if x * side > 0)
            self.assertTrue(all(b - a >= NODE_HEIGHT for a, b in zip(ys, ys[1:])))
        self.assertGreater(ROW_GAP, NODE_HEIGHT)

    def test_shared_question_graph_respects_exam_lock(self):
        nodes = [{"meta": {"id": key, "title": key}, "path": key + ".md", "body": ""}
                 for key in ("A", "B", "C")]
        question = dict(id="Q-LOCK", primary_node_id="A", related_node_ids=["B"])
        other = dict(id="Q-ALLOW", primary_node_id="A", related_node_ids=["C"])
        snapshot = SimpleNamespace(nodes=lambda scope: nodes, redirects={},
                                   exercises=lambda scope: (question, other))
        _, edges = relationships(snapshot, LearningScope(), "A", can_reveal=lambda q: q != "Q-LOCK")
        self.assertEqual({(e.kind, e.target) for e in edges}, {("shared_question", "C")})

    def test_count_axis_labels_and_native_render(self):
        for maximum in (0, 1, 2, 5, 17, 100, 1038):
            ticks = count_axis(maximum)
            self.assertEqual(ticks[0], 0)
            self.assertGreaterEqual(ticks[-1], maximum)
            self.assertTrue(all(isinstance(t, int) for t in ticks))
        self.assertEqual(date_labels(1, 180), [0])
        self.assertEqual(date_labels(30, 400)[-1], 29)
        self.assertLess(len(date_labels(30, 400)), 10)
        chart = TrendChart()
        chart.resize(700, 280)
        chart.set_history([dict(submitted_at="2026-01-10T12:00:00", correct=True, elapsed_ms=1000),
                           dict(submitted_at="2026-01-10T12:00:01", correct=False),
                           dict(submitted_at="2026-01-12T12:00:00", correct=True)])
        for dark in (False, True):
            self.app.setProperty("xcDark", dark)
            self.assertFalse(chart.grab().isNull())
            self.assertEqual(len(chart.regions), 2)
            self.assertIn("1/2 正确", chart.accessibleDescription())
        chart.set_history([])
        self.assertFalse(chart.grab().isNull())
        self.assertEqual(chart.regions, [])
        chart.deleteLater()
