"""Coverage counts distinguish draft content, links and source provenance."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'scripts'))
from report import coverage


class CoverageReportTests(unittest.TestCase):
    def test_counts_distinct_links_and_unverified_non_original_sources(self):
        module = {'id': 'm', 'categories': [{'models': [{'nodes': [
            {'id': 'A', 'status': 'draft'}, {'id': 'B', 'status': 'candidate'},
            {'id': 'C', 'status': 'published'}]}]}]}
        questions = [
            {'module': 'm', 'primary_node_id': 'A', 'related_node_ids': ['A', 'B'],
             'source': {'type': 'original', 'verified': False}},
            {'module': 'm', 'primary_node_id': 'A', 'related_node_ids': [],
             'source': {'type': 'user_provided', 'verified': False}},
            {'module': 'm', 'primary_node_id': None, 'related_node_ids': [],
             'source': {'type': 'exam', 'verified': True}},
            {'module': 'other', 'primary_node_id': 'OTHER', 'related_node_ids': ['C'],
             'source': {'type': 'original', 'verified': False}},
        ]
        result = coverage(module, questions)
        self.assertEqual((result['categories'], result['models'], result['nodes']), (1, 1, 3))
        self.assertEqual(result['statuses'], {'candidate': 1, 'draft': 1, 'verified': 0,
                                              'published': 1, 'deprecated': 0})
        self.assertEqual((result['questions'], result['linked_questions'], result['linked_nodes']), (3, 2, 3))
        self.assertEqual((result['nodes_without_questions'], result['questions_without_links']), (0, 1))
        self.assertEqual((result['unverified_sources'], result['original_questions']), (1, 1))


if __name__ == '__main__':
    unittest.main()
