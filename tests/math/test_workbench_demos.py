import unittest
from collections import Counter
from fractions import Fraction
from itertools import product

from scripts.demo_models import cooperative_work, equal_sum_pairs, period_growth, relative_motion, two_set_inclusion


class WorkbenchDemoTests(unittest.TestCase):
    def test_equal_sum_frequencies_and_total_from_independent_pairs(self):
        for n in (1, 3, 6, 20):
            sums = Counter(a + b for a, b in product(range(n), repeat=2))
            counts, total = equal_sum_pairs(n)
            self.assertEqual(counts, tuple(sums[index] for index in sorted(sums)))
            self.assertEqual(total, sum(sums[a + b] for a, b in product(range(n), repeat=2)))
        for bad in (0, 21, True, 3.0):
            with self.assertRaises(ValueError):
                equal_sum_pairs(bad)

    def test_work_recognizes_equal_and_extreme_rates(self):
        for a, b in ((1, 120), (8, 8), (6, 3)):
            rates, time = cooperative_work(a, b)
            self.assertEqual(time * rates[0] + time * rates[1], 1)
            self.assertEqual(time, Fraction(a * b, a + b))
        with self.assertRaises(ValueError):
            cooperative_work(0, 2)

    def test_motion_positions_and_no_pursuit(self):
        duration, elapsed, a, b = relative_motion(120, 40, 20, 50)
        self.assertEqual((duration, elapsed, a, b), (2, 1, 40, 100))
        self.assertEqual(relative_motion(120, 40, 20, 100)[2:], (80, 80))
        self.assertEqual(relative_motion(30, 50, 20, 100, pursuit=True)[2:], (50, 50))
        with self.assertRaises(ValueError):
            relative_motion(30, 20, 20, pursuit=True)
        with self.assertRaises(ValueError):
            relative_motion(0, 20, 20)

    def test_inclusion_matches_counting_members_of_real_sets(self):
        universe = set(range(30))
        a, b = set(range(18)), set(range(12, 26))
        self.assertEqual(two_set_inclusion(len(universe), len(a), len(b), len(a & b)),
                         (len(a - b), len(a & b), len(b - a), len(universe - (a | b))))
        self.assertEqual(two_set_inclusion(0, 0, 0, 0), (0, 0, 0, 0))
        for bad in (1, 15):
            with self.assertRaises(ValueError):
                two_set_inclusion(30, 18, 14, bad)

    def test_period_growth_uses_second_period_base(self):
        self.assertEqual(period_growth(100, 20, -10), (120, 108, Fraction(2, 25)))
        self.assertEqual(period_growth(100, 0, 0), (100, 100, 0))
        with self.assertRaises(ValueError):
            period_growth(100, -100, 0)
