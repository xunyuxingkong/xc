"""Decoded images are reusable, bounded and isolated from callers."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication, QLabel, QTextEdit, QTreeWidget

from xc.rich_text import RasterCache
from xc.exam_panel import ExamPanel
from xc.paper_panel import PaperBrowsePanel
from xc.repository import Repository


class RasterCacheTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        image = QImage(8, 8, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.red)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(image.save(buffer, 'PNG'))
        self.data = bytes(buffer.data())
        self.size = QImage.fromData(self.data).sizeInBytes()

    def test_eviction_by_bytes_and_count(self):
        for budget, count in [(2 * self.size, 64), (32 * self.size, 2)]:
            cache = RasterCache(budget, count)
            load = Mock(return_value=self.data)
            for key in 'ABAC':
                cache.get(key, load)
            self.assertEqual(list(cache.images), ['A', 'C'])
            self.assertEqual(cache.used, 2 * self.size)
            self.assertEqual(load.call_count, 3)
            cache.clear()
            self.assertEqual(cache.used, 0)
            self.assertFalse(cache.images)

    def test_failed_decode_retries_and_caller_cannot_mutate_cache(self):
        cache = RasterCache()
        load = Mock(side_effect=[None, b'invalid', self.data])
        self.assertTrue(cache.get('A', load).isNull())
        self.assertTrue(cache.get('A', load).isNull())
        cache.get('A', load).fill(Qt.GlobalColor.blue)
        self.assertEqual(cache.get('A', load).pixelColor(0, 0).red(), 255)
        self.assertEqual(load.call_count, 3)

    def test_oversized_image_is_displayed_without_retention(self):
        cache = RasterCache(self.size - 1)
        self.assertFalse(cache.get('A', lambda: self.data).isNull())
        self.assertEqual(cache.used, 0)

    def test_paper_cache_does_not_hide_changed_or_missing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'questions/assets/test.png'
            path.parent.mkdir(parents=True)
            path.write_bytes(self.data)
            repo = Repository(root, root / 'index.sqlite3')
            repo.get = Mock(return_value=dict(path=path.name, sha256=hashlib.sha256(self.data).hexdigest()))
            panel = SimpleNamespace(repo=repo, image_cache=RasterCache())

            def picture():
                return PaperBrowsePanel.images(panel, {}, {'assets': ['A']}, {})['xc-asset:A']

            self.assertFalse(picture().isNull())
            path.write_bytes(b'x' * len(self.data))
            self.assertIsNone(picture())
            path.unlink()
            self.assertIsNone(picture())

    def test_exact_entry_limit_and_lru_hit_order(self):
        cache = RasterCache(32 * 1024 * 1024, 64)
        load = Mock(return_value=self.data)
        for index in range(64):
            cache.get(f'K{index}', load)
        self.assertEqual(len(cache.images), 64)
        self.assertEqual(load.call_count, 64)
        cache.get('K0', load)
        cache.get('K64', load)
        self.assertEqual(load.call_count, 65)
        self.assertIn('K0', cache.images)
        self.assertNotIn('K1', cache.images)
        self.assertIn('K64', cache.images)

    def test_exact_32mib_pixel_budget_and_eviction(self):
        def png(color, width=2048, height=1024):
            image = QImage(width, height, QImage.Format.Format_RGB32)
            image.fill(color)
            buffer = QBuffer()
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            self.assertTrue(image.save(buffer, 'PNG'))
            return bytes(buffer.data())

        images = [png(color) for color in (Qt.GlobalColor.red, Qt.GlobalColor.green,
                                           Qt.GlobalColor.blue, Qt.GlobalColor.yellow,
                                           Qt.GlobalColor.magenta)]
        size = QImage.fromData(images[0]).sizeInBytes()
        self.assertEqual(size * 4, 32 * 1024 * 1024)
        cache = RasterCache()
        load = Mock(side_effect=images)
        for index in range(5):
            cache.get(f'M{index}', load)
        self.assertEqual(len(cache.images), 4)
        self.assertEqual(cache.used, 32 * 1024 * 1024)
        self.assertNotIn('M0', cache.images)
        self.assertEqual(cache.get('M4', load).pixelColor(0, 0).red(),
                         QImage.fromData(images[4]).pixelColor(0, 0).red())

    def test_paper_sha_change_invalidates_cached_pixels(self):
        blue = QImage(8, 8, QImage.Format.Format_RGB32)
        blue.fill(Qt.GlobalColor.blue)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(blue.save(buffer, 'PNG'))
        other = bytes(buffer.data())

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'test.png'
            path.write_bytes(self.data)

            class VerifiedRepo:
                def verified_asset(self, identifier):
                    data = path.read_bytes()
                    return (path, hashlib.sha256(data).hexdigest(), data)

            panel = SimpleNamespace(repo=VerifiedRepo(), image_cache=RasterCache())

            def picture():
                return PaperBrowsePanel.images(panel, {}, {'assets': ['A']}, {})['xc-asset:A']

            self.assertEqual(picture().pixelColor(0, 0).red(), 255)
            self.assertEqual(len(panel.image_cache.images), 1)
            path.write_bytes(other)
            self.assertEqual(picture().pixelColor(0, 0).blue(), 255)
            # 旧摘要条目仍在 LRU 中，但新摘要是新键，不会复用旧像素。
            self.assertEqual(len(panel.image_cache.images), 2)
            self.assertIn(hashlib.sha256(other).hexdigest(), panel.image_cache.images)

    def test_exam_session_switch_clears_and_reloads_images(self):
        red = self.data
        blue = QImage(8, 8, QImage.Format.Format_RGB32)
        blue.fill(Qt.GlobalColor.blue)
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        self.assertTrue(blue.save(buffer, 'PNG'))
        asset = Mock(side_effect=lambda session, aid: red if session == 'A' else bytes(buffer.data()))
        panel = SimpleNamespace(session='A', image_session='A', image_cache=RasterCache(),
                                service=SimpleNamespace(asset=asset),
                                summary=SimpleNamespace(setText=Mock()))
        self.assertEqual(ExamPanel.exam_image(panel, 'X').pixelColor(0, 0).red(), 255)
        ExamPanel.exam_image(panel, 'X')
        self.assertEqual(asset.call_count, 1)
        panel.session = 'B'
        self.assertEqual(ExamPanel.exam_image(panel, 'X').pixelColor(0, 0).blue(), 255)
        self.assertEqual(asset.call_count, 2)

    def test_paper_reload_clears_image_cache_on_revision_change(self):
        # Digest-keyed cache: same index revision keeps decoded figures
        # across reload/showEvent; a new revision clears it.
        cache = RasterCache()
        self.assertFalse(cache.get('A', lambda: self.data).isNull())
        revision = [1]
        panel = SimpleNamespace(
            image_cache=cache,
            repo=SimpleNamespace(search=lambda *args, **kwargs: [],
                                 revision=lambda: revision[0]),
            drafts=lambda: False,
            current_paper=None,
            tree=QTreeWidget(),
            summary=QLabel(),
            detail=QTextEdit(),
            set_slot_buttons=lambda: None,
            filter_changed=lambda: None,
        )
        self.addCleanup(panel.tree.close)
        PaperBrowsePanel.reload(panel)
        self.assertFalse(cache.images)  # first reload stamps the revision
        self.assertFalse(cache.get('A', lambda: self.data).isNull())
        PaperBrowsePanel.reload(panel)
        self.assertTrue(cache.images)  # same revision: keep decoded figures
        revision[0] = 2
        PaperBrowsePanel.reload(panel)
        self.assertFalse(cache.images)
        self.assertEqual(cache.used, 0)
