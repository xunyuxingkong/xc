import unittest
from fractions import Fraction
from itertools import product
from math import lcm


class DraftMathBoundaryTests(unittest.TestCase):
    def test_congruence_rules_against_enumeration(self):
        moduli = (5, 6, 7)
        period = lcm(*moduli)
        for remainder, answers in ((1, (1, 1, 1)), (8, (3, 2, 1)), (-4, (1, 2, 3))):
            with self.subTest(answers=answers):
                hits = [n for n in range(1, 2 * period + 1)
                        if tuple(n % m for m in moduli) == answers]
                self.assertEqual(hits, [n for n in range(1, 2 * period + 1) if (n - remainder) % period == 0])
        self.assertEqual([n for n in range(1, 29) if n % 4 == 1 and n % 7 == 3], [17])

    def test_fractional_share_and_zero_difference(self):
        share = Fraction(1, 2 + 3)
        self.assertEqual((2 * share, 3 * share), (Fraction(2, 5), Fraction(3, 5)))
        self.assertEqual([n for n in range(1, 4) if n - n == 0], [1, 2, 3])

    def test_profit_denominator_and_adjustment_direction(self):
        self.assertEqual(Fraction(125 - 100, 100), Fraction(1, 4))
        self.assertEqual(Fraction(125 - 100, 125), Fraction(1, 5))
        candidates = {30 * (400 - count) - 60 * count: count for count in range(401)}
        self.assertEqual(candidates[9750], 25)
        self.assertNotIn(12180, candidates)

    def test_divisibility_constraint_does_not_determine_unique_quantity(self):
        hits = [(a, b, c) for a, b, c in product(range(1, 15), repeat=3)
                if 28 * a + 32 * b + 33 * c == 400]
        self.assertTrue(hits)
        self.assertTrue(all(c % 4 == 0 for _, _, c in hits))
        self.assertEqual(max(c for _, _, c in hits), 4)

    def test_contrapositive_truth_table(self):
        rows = list(product((False, True), repeat=2))

        def implies(p, q):
            return not p or q

        self.assertTrue(all(implies(p, q) == implies(not q, not p) for p, q in rows))
        self.assertTrue(any(implies(p, q) != implies(q, p) for p, q in rows))
