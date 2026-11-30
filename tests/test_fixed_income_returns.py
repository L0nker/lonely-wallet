import ast
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')


def load_percentage_helper():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_fixed_income_return_percentages')
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {'math': math}
    exec(compile(module, 'app/main.py', 'exec'), namespace)
    return namespace[node.name]


def load_currency_helper():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_fixed_income_currency_number')
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {'math': math}
    exec(compile(module, 'app/main.py', 'exec'), namespace)
    return namespace[node.name]


class FixedIncomeReturnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calculate = staticmethod(load_percentage_helper())
        cls.parse_currency = staticmethod(load_currency_helper())

    def test_gross_variation_and_net_return_are_distinct(self):
        self.assertEqual(self.calculate(10000, 11000, 10750), (10.0, 7.5))

    def test_missing_net_balance_does_not_reuse_gross_variation(self):
        self.assertEqual(self.calculate(10000, 11000, None), (10.0, None))

    def test_invalid_or_zero_principal_returns_unavailable_percentages(self):
        self.assertEqual(self.calculate(0, 11000, 10750), (None, None))
        self.assertEqual(self.calculate(-10, 100, 90), (None, None))

    def test_additional_redemption_discount_accepts_brazilian_currency_format(self):
        self.assertEqual(self.parse_currency('1.234,56'), 1234.56)
        self.assertEqual(self.parse_currency('250,00'), 250.0)
        self.assertEqual(self.parse_currency(''), 0.0)
        with self.assertRaises(ValueError):
            self.parse_currency('-1,00')

    def test_renda_fixa_summary_has_separate_variation_and_profitability_columns(self):
        self.assertIn("['variacao_pct','Variação'", HTML)
        self.assertIn("['lucro_pct','Rentabilidade'", HTML)
        self.assertIn("['ticker','variacao_pct','lucro_pct','valor_atual','saldo_liquido_estimado'", HTML)

    def test_missing_net_tax_estimate_renders_as_unavailable(self):
        self.assertIn("Dados insuficientes para calcular a rentabilidade líquida.", HTML)
        self.assertIn("profitabilityComplete=validProfitabilityItems.length===allCategoryItems.length", HTML)

    def test_optional_additional_redemption_discount_is_recorded_and_applied(self):
        self.assertIn("field('desconto_resgate','Outros descontos no resgate (R$)','0,00')", HTML)
        self.assertIn("total_extra_discount = sum", MAIN)
        self.assertIn("gross_balance - total_iof - total_ir - total_extra_discount", MAIN)


if __name__ == '__main__':
    unittest.main()
