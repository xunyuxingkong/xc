import unittest
from collections import Counter
from itertools import product, permutations, combinations_with_replacement

def formula(n):
    if n < 1: raise ValueError('n must be positive')
    return n*(2*n*n+1)//3

def count(pairs):
    frequencies=Counter(a+b for a,b in pairs)
    return sum(v*v for v in frequencies.values())

class SumEqualTests(unittest.TestCase):
    def test_independent_enumeration(self):
        for n in range(1,51):
            with self.subTest(n=n): self.assertEqual(formula(n),count(product(range(n),repeat=2)))
    def test_example_and_probability_numerator(self):
        self.assertEqual(count(product([5,6,7],repeat=2)),19)
        self.assertEqual(count(product([2,5,8,11],repeat=2)),44)
        self.assertEqual(count(product(range(1,7),repeat=2)),146)
    def test_non_arithmetic(self):
        self.assertEqual(count(product([5,6,9],repeat=2)),15)
        self.assertNotEqual(count(product([5,6,9],repeat=2)),formula(3))
    def test_no_repeat_and_unordered(self):
        self.assertNotEqual(count(permutations(range(3),2)),formula(3))
        self.assertNotEqual(count(combinations_with_replacement(range(3),2)),formula(3))
    def test_invalid_n(self):
        with self.assertRaises(ValueError): formula(0)

if __name__=='__main__': unittest.main()
