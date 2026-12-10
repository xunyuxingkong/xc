import unittest

from xc.render import mathml


class FormulaRenderingTests(unittest.TestCase):
    def test_cases_with_surrounding_content_are_rendered_without_data_loss(self):
        source = r'x+\begin{cases}a\\b\end{cases}+y'
        result = mathml(source)
        self.assertIn('<mtable', result)
        self.assertIn('<mi>x</mi>', result)
        self.assertIn('<mi>y</mi>', result)

    def test_unterminated_text_falls_back(self):
        source = r'\text{bad'
        self.assertIn(source, mathml(source))
        self.assertTrue(mathml(source).startswith('<pre>'))

    def test_top_level_cases_remains_supported(self):
        self.assertIn('<mtable', mathml(r'\begin{cases}a\\b\end{cases}'))

    def test_text_preserves_spaces_and_escapes_html(self):
        self.assertIn('<mtext>hello world &amp; more</mtext>', mathml(r'\text{hello world & more}'))

    def test_spaces_around_math_groups_do_not_break_rendering(self):
        result = mathml(r'\frac { 1 } { 2 } + x ^ 2')
        self.assertIn('<mfrac>', result)
        self.assertIn('<msup>', result)

    def test_matrix_and_aligned_rows_are_rendered(self):
        matrix = mathml(r'\begin{pmatrix}a&b\\c&d\end{pmatrix}')
        self.assertEqual(matrix.count('<mtr>'), 2)
        self.assertEqual(matrix.count('<mtd>'), 4)
        self.assertIn('<mo>(</mo>', matrix)
        self.assertIn('<mo>)</mo>', matrix)
        self.assertEqual(mathml(r'\begin{aligned}a&=b\\c&=d\end{aligned}').count('<mtr>'), 2)

    def test_incomplete_or_unknown_environment_falls_back(self):
        for source in (r'\begin{matrix}a&b', r'\begin{array}a\end{array}'):
            self.assertTrue(mathml(source).startswith('<pre>'))

    def test_binomial_and_greek_symbols_render(self):
        result = mathml(r'\binom{n}{k}+\omega+\Delta')
        self.assertIn('linethickness="0"', result)
        self.assertIn('ω', result)
        self.assertIn('Δ', result)


if __name__ == '__main__':
    unittest.main()
