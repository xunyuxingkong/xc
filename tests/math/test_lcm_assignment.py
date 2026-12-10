"""Check the integer assignment and scale invariance for QR-NUM-01-004."""
import unittest
from fractions import Fraction
from math import lcm


class LcmAssignmentTests(unittest.TestCase):
    def test_smallest_integer_assignment_by_enumeration(self):
        for quantities in [(2, 3), (4, 6, 8), (18, 30, 50), (12, 12, 1)]:
            with self.subTest(quantities=quantities):
                smallest = next(candidate for candidate in range(1, 1001)
                                if all(candidate % quantity == 0 for quantity in quantities))
                self.assertEqual(lcm(*quantities), smallest)

    def test_example_amount_cannot_be_inferred_from_item_counts(self):
        for budget in (Fraction(225), Fraction(450), Fraction(900)):
            calculator, stapler, folder = (budget / units for units in (18, 30, 50))
            self.assertEqual((budget - 6 * calculator - 8 * stapler) / folder, 20)
