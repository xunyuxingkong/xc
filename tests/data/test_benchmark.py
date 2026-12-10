"""The performance fixture must remain valid and isolated from real data."""
import unittest

from scripts.benchmark_v2 import benchmark


class BenchmarkFixtureTests(unittest.TestCase):
    def test_small_synthetic_dataset_indexes_and_searches(self):
        result = benchmark(nodes=3, questions=6, images=1, samples=5)
        self.assertTrue(result['synthetic'])
        self.assertEqual((result['nodes'], result['questions'], result['images']), (3, 6, 1))
        self.assertGreater(result['source_bytes'], 0)
        self.assertGreaterEqual(result['search_p95_ms'], result['search_p50_ms'])
