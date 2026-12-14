"""The performance fixture must remain valid and isolated from real data."""
import unittest

from scripts.benchmark_v2 import benchmark


class BenchmarkFixtureTests(unittest.TestCase):
    def test_paper_pages_include_short_final_paper(self):
        result = benchmark(nodes=3, questions=126, images=0, samples=2, papers=True)
        self.assertEqual((result['slots'], result['papers'], result['pages']), (126, 2, 6))
        self.assertGreaterEqual(result['page_p95_ms'], result['page_p50_ms'])
        self.assertGreaterEqual(result['unchanged_refresh_seconds'], 0)
        self.assertGreater(result['index_bytes'], 0)

    def test_small_synthetic_dataset_indexes_and_searches(self):
        result = benchmark(nodes=3, questions=6, images=1, samples=5)
        self.assertTrue(result['synthetic'])
        self.assertEqual((result['nodes'], result['questions'], result['images']), (3, 6, 1))
        self.assertGreater(result['source_bytes'], 0)
        self.assertGreaterEqual(result['search_p95_ms'], result['search_p50_ms'])
