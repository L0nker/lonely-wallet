import ast
import math
import unittest
from datetime import date, timedelta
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


def load_daily_series_freshness_helper():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_fixed_income_daily_series_current')
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {
        'date': date, 'timedelta': timedelta,
        'datetime': type('FixedDatetime', (), {'now': staticmethod(lambda _tz=None: None)}),
        'TZ': None, 'b3_holidays': lambda _year: set(),
    }
    exec(compile(module, 'app/main.py', 'exec'), namespace)
    return namespace[node.name]


def load_cdi_merge_helper():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_fixed_income_merge_cdi_series')
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {'date': date, 'math': math, 'b3_holidays': lambda _year: set()}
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
        self.assertIn('fixedIncomeNetComplete=allCategoryItems.length>0&&fixedIncomeDiscountSummary.complete&&fixedIncomeInvested>0', HTML)

    def test_optional_additional_redemption_discount_is_recorded_and_applied(self):
        self.assertIn("field('desconto_resgate','Outros descontos no resgate (R$)','0,00')", HTML)
        self.assertIn("total_extra_discount = sum", MAIN)
        self.assertIn("gross_balance - total_iof - total_ir - total_extra_discount", MAIN)

    def test_cdi_series_allows_one_session_publication_delay_but_rejects_older_data(self):
        current = date(2026, 11, 30)
        check = load_daily_series_freshness_helper()
        self.assertTrue(check([(date(2026, 11, 26), 0.05)], '2026-11-30', current))
        self.assertTrue(check([(date(2026, 11, 27), 0.05)], '2026-11-30', current))
        self.assertFalse(check([(date(2026, 11, 25), 0.05)], '2026-11-30', current))
        self.assertFalse(check([(date(2026, 11, 26), 0.05)], '2026-11-30', current, max_stale_sessions=0))
        self.assertTrue(check([(date(2026, 11, 27), 0.05)], '2026-11-30', current, max_stale_sessions=0))

    def test_fixed_income_does_not_mix_calculated_and_uncalculated_lots(self):
        self.assertIn('has_uncalculated_lot = False', MAIN)
        self.assertIn('if has_uncalculated_lot or not has_calculated:', MAIN)
        self.assertNotIn('total_value += principal\n            warnings.append(error)', MAIN)

    def test_fixed_income_header_allocates_all_six_metrics_on_one_row(self):
        self.assertIn('repeat(6,minmax(0,1fr)) 24px', HTML)
        self.assertIn('min-height:64px', HTML)
        self.assertIn('overflow-wrap:anywhere', HTML)

    def test_fixed_income_tooltips_only_show_gross_and_net_profit(self):
        self.assertIn("return `Lucro bruto: ${gross===null?'—':brl(gross)}`", HTML)
        self.assertIn("return `Lucro líquido: ${available?brl(Number(raw)-invested):'—'}`", HTML)
        tooltip_block = HTML[HTML.index('function variationMoneyHint'):HTML.index('window.hideVariationMoneyTooltip')]
        self.assertNotIn('Ganho bruto pelo indexador:', tooltip_block)
        self.assertNotIn('Saldo bruto: ${brl(item.valor_atual)}', tooltip_block)
        self.assertNotIn('IOF estimado:', tooltip_block)
        self.assertNotIn('IR estimado:', tooltip_block)
        self.assertNotIn('Outros descontos:', tooltip_block)

    def test_fixed_income_tooltips_use_actual_gains_not_rounded_percentages(self):
        self.assertIn("Lucro bruto: ${gross===null?'—':brl(gross)}", HTML)
        self.assertIn("Lucro líquido: ${available?brl(Number(raw)-invested):'—'}", HTML)

    def test_fixed_income_class_summary_uses_capital_weighted_returns(self):
        self.assertIn('fixedIncomeVariationComplete', HTML)
        self.assertIn('(fixedIncomeDiscountSummary.total-fixedIncomeInvested)/fixedIncomeInvested*100', HTML)

    def test_cdi_daily_series_is_completed_from_annualized_official_series(self):
        merge = load_cdi_merge_helper()
        start = date(2026, 11, 25)
        daily = [(date(2026, 11, 26), 0.050788)]
        annual = [(date(2026, 11, 27), 13.65)]
        result = merge(daily, annual, start, date(2026, 11, 30))
        self.assertEqual([point[0] for point in result], [date(2026, 11, 26), date(2026, 11, 27)])
        self.assertAlmostEqual(result[-1][1], 0.050788, places=5)

    def test_daily_cdi_observation_wins_over_annualized_fallback(self):
        merge = load_cdi_merge_helper()
        day = date(2026, 11, 27)
        result = merge([(day, 0.051)], [(day, 13.65)], date(2026, 11, 26), day)
        self.assertEqual(result, [(day, 0.051)])


if __name__ == '__main__':
    unittest.main()
