"""Decoded images are reusable, bounded and isolated from callers."""
import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage

from xc.rich_text import RasterCache
from xc.paper_panel import PaperBrowsePanel
from xc.repository import Repository


class RasterCacheTests(unittest.TestCase):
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
