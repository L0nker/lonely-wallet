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
    nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef)
             and item.name in ('_fixed_income_expected_business_sessions', '_fixed_income_daily_series_current')]
    module = ast.Module(body=nodes, type_ignores=[])
    namespace = {
        'date': date, 'timedelta': timedelta,
        'datetime': type('FixedDatetime', (), {'now': staticmethod(lambda _tz=None: None)}),
        'TZ': None, 'b3_holidays': lambda _year: set(),
    }
    exec(compile(module, 'app/main.py', 'exec'), namespace)
    return namespace['_fixed_income_daily_series_current']


def load_cdi_merge_helper():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_fixed_income_merge_cdi_series')
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {'date': date, 'math': math, 'b3_holidays': lambda _year: set()}
    exec(compile(module, 'app/main.py', 'exec'), namespace)
    return namespace[node.name]


def load_application_date_helper():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_fixed_income_application_date')
    module = ast.Module(body=[node], type_ignores=[])
    namespace = {'date': date, 'datetime': __import__('datetime').datetime, 'TZ': None}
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

    def test_variation_pills_match_profitability_without_value_hint_underline(self):
        daily_row = HTML.split("['variacao_dia','Variação'", 1)[1].split("['variacao_pct'", 1)[0]
        percentage_row = HTML.split("['variacao_pct','Variação'", 1)[1].split("['lucro_pct'", 1)[0]
        for row in (daily_row, percentage_row):
            self.assertIn('variation-money-trigger', row)
            self.assertNotIn('value-hint', row)
            self.assertIn('showVariationMoneyTooltip(event,this)', row)
        self.assertIn('.variation-pill.variation-money-trigger{cursor:default;border:0!important;text-decoration:none!important;', HTML)
        self.assertNotIn('cursor:help!important', HTML[HTML.index('v6.1.46: tooltips de Variação'):])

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

    def test_dashboard_calculates_fixed_income_while_using_cached_market_quotes(self):
        start = MAIN.index("@app.route('/api/dashboard')")
        end = MAIN.index("# Consulta de renda variável", start)
        dashboard = MAIN[start:end]
        self.assertEqual(
            dashboard.count("carteira(use_cached_market_quotes=True).json"), 2
        )
        self.assertNotIn("carteira(use_cached_quotes=True).json", dashboard)

    def test_fixed_income_does_not_mix_calculated_and_uncalculated_lots(self):
        self.assertIn('has_uncalculated_lot = False', MAIN)
        self.assertIn('if has_uncalculated_lot or not has_calculated:', MAIN)
        self.assertNotIn('total_value += principal\n            warnings.append(error)', MAIN)

    def test_fixed_income_header_allocates_all_six_metrics_on_one_row(self):
        self.assertIn('repeat(6,minmax(0,.72fr)) 28px', HTML)
        self.assertIn('repeat(6,minmax(0,.72fr)) 26px', HTML)

    def test_fixed_income_tooltips_match_variable_asset_copy(self):
        self.assertIn('return `Quanto uma variação de ${pct(change)} representa?\\n${brl(amount)}`', HTML)
        self.assertIn('return `Quanto uma rentabilidade de ${pct(profitability)} representa?\\n${brl(amount)}`', HTML)
        self.assertNotIn('return `Lucro bruto:', HTML)
        self.assertNotIn('return `Lucro líquido:', HTML)

    def test_net_balance_cell_has_no_redundant_tooltip(self):
        marker = "['saldo_liquido_estimado','Saldo com descontos',i=>{"
        start = HTML.index(marker)
        end = HTML.index("  }],", start)
        cell = HTML[start:end]
        self.assertIn('return `<td data-col=\"saldo_liquido_estimado\">${available?brl(i.saldo_com_descontos):\'—\'}</td>`;', cell)
        self.assertNotIn('data-hint', cell)
        self.assertNotIn('showVariationMoneyTooltip', cell)

    def test_fixed_income_form_captures_issue_and_integralization_dates_for_2027_transition(self):
        self.assertIn("field('data_emissao','Data de emissão (para LCI, LCA, CRI, CRA e LIG)','','date')", HTML)
        self.assertIn("field('data_integralizacao','Data de integralização (para LCI, LCA, CRI, CRA e LIG)','','date')", HTML)
        assert_dates = MAIN[MAIN.index('def _fixed_income_issuance_dates'):MAIN.index('def _fixed_income_tax_profile')]
        self.assertIn("'data_emissao'", assert_dates)
        self.assertIn("'data_integralizacao'", assert_dates)

    def test_fixed_income_class_summary_uses_capital_weighted_returns(self):
        self.assertIn('fixedIncomeVariationComplete', HTML)
        self.assertIn('(fixedIncomeDiscountSummary.total-fixedIncomeInvested)/fixedIncomeInvested*100', HTML)



    def test_fixed_income_factor_uses_published_rates_and_preserves_publication_warning(self):
        tree = ast.parse(MAIN)
        node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                    and item.name == '_fixed_income_factor')
        warning = 'Último pregão do indexador ainda não publicado (30/11/2026); cálculo atualizado até a última observação oficial (27/11/2026).'
        namespace = {
            'unicodedata': __import__('unicodedata'), 're': __import__('re'),
            'date': date, 'timedelta': timedelta, 'math': math,
            '_fixed_income_rate_terms': lambda indexer, form, rate: (120.0, 0.0, False),
            '_fixed_income_rate_periodicity': lambda rate, default='annual': 'annual',
            '_fixed_income_get_annual_index_points': lambda *args: ([(date(2026, 11, 27), 13.65, 'annual')], warning),
            '_fixed_income_b3_accumulate_rate_points': lambda *args: 1.0042,
            'app': type('App', (), {'logger': type('Logger', (), {'warning': staticmethod(lambda *a, **k: None)})()}),
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app/main.py', 'exec'), namespace)
        factor, calculation_warning = namespace[node.name](
            {'indexador': 'CDI', 'forma': 'Pós-fixado', 'taxa': '120% do CDI'},
            '2026-11-26', '2026-12-01'
        )
        self.assertEqual(factor, 1.0042)
        self.assertEqual(calculation_warning, warning)

    def test_calculated_fixed_income_positions_keep_the_lag_warning_visible(self):
        self.assertIn("if error:\n                warnings.append(error)", MAIN)
        self.assertIn("return max(0.01, float(factor)), calculation_warning", MAIN)

    def test_cdi_daily_series_accepts_only_one_missing_trailing_publication(self):
        tree = ast.parse(MAIN)
        node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                    and item.name == '_fixed_income_get_annual_index_points')
        expected = [date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 30)]
        freshness_calls = []
        namespace = {
            'date': date, 'timedelta': timedelta, 'math': math,
            'requests': type('Requests', (), {'RequestException': Exception}),
            'app': type('App', (), {'logger': type('Logger', (), {'warning': staticmethod(lambda *a, **k: None)})()}),
            '_sgs_series': lambda series_id, start, end: (
                [(expected[0], 0.0507), (expected[1], 0.0508)] if series_id == 12
                else [(expected[0], 13.65), (expected[1], 13.65)]
            ),
            '_fixed_income_expected_business_sessions': lambda start, end: expected,
            '_fixed_income_cdi_mirror_annual_points': lambda start, end: ([], None),
            '_fixed_income_daily_series_current': lambda points, end, max_stale_sessions=0: (
                freshness_calls.append(max_stale_sessions) or max_stale_sessions == 1
            ),
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app/main.py', 'exec'), namespace)
        points, warning = namespace[node.name](4389, 12, date(2026, 11, 26), date(2026, 12, 1))
        self.assertEqual([point[0] for point in points], expected[:2])
        self.assertIn('cálculo atualizado até a última observação oficial (27/11/2026)', warning)
        self.assertEqual(freshness_calls, [1])

    def test_cdi_daily_series_still_rejects_internal_or_multiple_missing_sessions(self):
        tree = ast.parse(MAIN)
        node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                    and item.name == '_fixed_income_get_annual_index_points')
        expected = [date(2026, 11, 26), date(2026, 11, 27), date(2026, 11, 30)]
        namespace = {
            'date': date, 'timedelta': timedelta, 'math': math,
            'requests': type('Requests', (), {'RequestException': Exception}),
            'app': type('App', (), {'logger': type('Logger', (), {'warning': staticmethod(lambda *a, **k: None)})()}),
            '_sgs_series': lambda series_id, start, end: (
                [(expected[0], 0.0507), (expected[2], 0.0509)] if series_id == 12
                else [(expected[0], 13.65), (expected[2], 13.65)]
            ),
            '_fixed_income_expected_business_sessions': lambda start, end: expected,
            '_fixed_income_cdi_mirror_annual_points': lambda start, end: ([], None),
            '_fixed_income_daily_series_current': lambda *a, **k: True,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app/main.py', 'exec'), namespace)
        _points, warning = namespace[node.name](4389, 12, date(2026, 11, 26), date(2026, 12, 1))
        self.assertIsNotNone(warning)
        self.assertIn('Histórico do indexador incompleto', warning)

    def test_fixed_income_header_does_not_convert_null_variation_to_zero(self):
        self.assertIn("item.variacao_valor!==null&&item.variacao_valor!==undefined&&item.variacao_valor!==''", HTML)

    def test_cdi_daily_series_is_completed_from_annualized_official_series(self):
        merge = load_cdi_merge_helper()
        start = date(2026, 11, 25)
        daily = [(date(2026, 11, 26), 0.050788)]
        annual = [(date(2026, 11, 27), 13.65)]
        result = merge(daily, annual, start, date(2026, 11, 30))
        self.assertEqual([point[0] for point in result], [date(2026, 11, 26), date(2026, 11, 27)])
        self.assertEqual(result[-1][1:], (13.65, 'annual'))

    def test_daily_cdi_observation_wins_over_annualized_fallback(self):
        merge = load_cdi_merge_helper()
        day = date(2026, 11, 27)
        result = merge([(day, 0.051)], [(day, 13.65)], date(2026, 11, 26), date(2026, 11, 28))
        self.assertEqual(result, [(day, 0.051, 'daily')])


    def test_daily_observation_is_preferred_to_annual_fallback(self):
        tree = ast.parse(MAIN)
        node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                    and item.name == '_fixed_income_get_annual_index_points')
        namespace = {
            'date': date, 'timedelta': timedelta, 'math': math,
            'requests': type('Requests', (), {'RequestException': Exception}),
            'app': type('App', (), {'logger': type('Logger', (), {'warning': staticmethod(lambda *a, **k: None)})()}),
            '_sgs_series': lambda series_id, start, end: (
                [(date(2026, 11, 27), 0.050788)] if series_id == 12 else [(date(2026, 11, 27), 13.65)]
            ),
            '_fixed_income_expected_business_sessions': lambda start, end: [date(2026, 11, 27)],
            '_fixed_income_daily_series_current': lambda points, end, max_stale_sessions=0: True,
        }
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app/main.py', 'exec'), namespace)
        points, error = namespace[node.name](4389, 12, date(2026, 11, 27), date(2026, 11, 28))
        self.assertIsNone(error)
        self.assertEqual(points, [(date(2026, 11, 27), 0.050788, 'daily')])

    def test_b3_daily_factor_matches_published_precision(self):
        tree = ast.parse(MAIN)
        node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                    and item.name == '_fixed_income_b3_daily_index_factor')
        from decimal import Decimal, localcontext, ROUND_DOWN, ROUND_HALF_UP
        namespace = {'Decimal': Decimal, 'localcontext': localcontext,
                     'ROUND_DOWN': ROUND_DOWN, 'ROUND_HALF_UP': ROUND_HALF_UP}
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'app/main.py', 'exec'), namespace)
        self.assertEqual(str(namespace[node.name](13.65)), '0.00050788')
        self.assertEqual(str(namespace[node.name](14.65)), '0.00054266')

    def test_rate_parser_keeps_monthly_hybrid_spread_separate(self):
        tree = ast.parse(MAIN)
        nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef)
                 and item.name in ('_rate_number', '_fixed_income_rate_terms', '_fixed_income_rate_periodicity')]
        namespace = {'re': __import__('re'), 'unicodedata': __import__('unicodedata')}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'app/main.py', 'exec'), namespace)
        self.assertEqual(namespace['_fixed_income_rate_terms']('CDI', 'Híbrido', 'CDI + 1% a.m.'), (100.0, 1.0, True))
        self.assertEqual(namespace['_fixed_income_rate_periodicity']('CDI + 1% a.m.'), 'monthly')
        self.assertEqual(namespace['_fixed_income_rate_terms']('CDI', 'Pós-fixado', '120% do CDI'), (120.0, 0.0, False))


    def test_debenture_tax_profile_requires_the_individual_investor_exemption(self):
        tree = ast.parse(MAIN)
        nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef)
                 and item.name in ('_debenture_is_exempt_for_individuals',
                                   '_fixed_income_tax_profile')]
        namespace = {
            'unicodedata': __import__('unicodedata'), 're': __import__('re'),
            'date': date, 'datetime': __import__('datetime').datetime,
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'app/main.py', 'exec'), namespace)
        profile = namespace['_fixed_income_tax_profile']
        self.assertFalse(profile({'titulo': 'Debênture Incentivada'}, 'DEBENTURE INCENTIVADA')['ir'])
        self.assertTrue(profile({'titulo': 'Debênture de Infraestrutura'}, 'DEBENTURE INFRAESTRUTURA')['ir'])
        self.assertTrue(profile({'titulo': 'Debênture Incentivada', 'lei': '14.801'}, 'DEBENTURE')['ir'])

    def test_lca_tax_profile_remains_exempt(self):
        tree = ast.parse(MAIN)
        nodes = [item for item in tree.body if isinstance(item, ast.FunctionDef)
                 and item.name in ('_fixed_income_issuance_dates', '_fixed_income_tax_profile')]
        namespace = {
            'unicodedata': __import__('unicodedata'), 're': __import__('re'),
            'date': date, 'datetime': __import__('datetime').datetime,
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'app/main.py', 'exec'), namespace)
        self.assertEqual(namespace['_fixed_income_tax_profile']({'titulo': 'LCA'}, 'LCA', '2026-12-31'),
                         {'titulo': 'LCA', 'ir': False, 'iof': False})

    def test_fixed_income_catalog_includes_major_free_indexers_and_titles(self):
        self.assertIn("'IPCA-15','IGP-M','IGP-DI','INPC','TR','IPC-Fipe','INCC'", HTML)
        self.assertIn("'CDB','RDB','LC','LCI','LCA','LF','LH','LIG'", HTML)
        self.assertIn("'Debênture Incentivada','Debênture de Infraestrutura (Lei 14.801)','CRI','CRA','CDCA','CDA','Warrant Agropecuário (WA)','LCD','CCB','DPGE','COE'", HTML)
        self.assertIn("'Tesouro Selic (LFT)','Tesouro Prefixado (LTN)'", HTML)
        self.assertIn("'Tesouro IPCA+ (NTN-B Principal)'", HTML)

    def test_fixed_income_percentage_tooltips_use_the_same_prompts_as_variable_assets(self):
        self.assertIn('Quanto uma variação de ${pct(change)} representa?', HTML)
        self.assertIn('Quanto uma rentabilidade de ${pct(profitability)} representa?', HTML)
        self.assertNotIn('Lucro bruto: ${brl(item.variacao_valor)}', HTML)
        self.assertNotIn('Lucro líquido: ${brl(net-invested)}', HTML)
        self.assertNotIn('IOF estimado:', HTML)

    def test_fixed_income_discount_summary_uses_a_tooltip_on_total_value(self):
        self.assertIn("const fixedIncomeRealTooltip=fixedIncomeDiscountSummary.complete", HTML)
        self.assertIn('`Valor total com desconto\\n${brl(fixedIncomeDiscountSummary.total)}`', HTML)
        self.assertIn('class="fixed-income-total-value-tooltip" data-app-tooltip=', HTML)
        self.assertNotIn('fixedIncomeDiscountSubmetric', HTML)
        self.assertNotIn('fixed-income-discount-submetric', HTML)
        group = HTML[HTML.index("function renderPositionGroups("):HTML.index("// Os controles ficam em uma coluna própria")]
        self.assertNotIn('fixed-income-leading-group', group)
        self.assertIn('const categoryMetrics=`${categoryTitleMarkup}', group)

    def test_fixed_income_header_matches_standard_64px_card_height(self):
        self.assertIn('min-height:64px!important', HTML)
        self.assertIn('height:64px!important', HTML)
        self.assertIn('padding:15px 4px!important', HTML)

    def test_manual_fixed_income_purchase_uses_its_own_operation_date(self):
        resolve = load_application_date_helper()
        details = {'data_aplicacao': '2026-04-30', 'indexador': 'CDI', 'taxa': '120% CDI'}
        self.assertEqual(resolve(details, '2026-04-25'), date(2026, 4, 25))
        self.assertEqual(resolve(details, '2026-04-30'), date(2026, 4, 30))
        # Gross valuation and net-tax estimation must resolve the same date per lot.
        self.assertIn("_fixed_income_application_date(details, op['data'])", MAIN)
        self.assertIn("_fixed_income_application_date(details, operation.get('data'))", MAIN)

    def test_pluggy_snapshot_keeps_explicit_contract_application_date(self):
        resolve = load_application_date_helper()
        details = {'origem': 'Pluggy', 'pluggy_snapshot': 'PluggySnapshot:item', 'data_aplicacao': '2026-04-25'}
        self.assertEqual(resolve(details, '2026-11-30'), date(2026, 4, 25))

    def test_free_public_indexer_sources_include_ipca15_sidra_fallback(self):
        self.assertIn("'IPCA-15': (7062, 355)", MAIN)
        self.assertIn("'IPCA': (1737, 63)", MAIN)
        self.assertIn("'INPC': (1736, 44)", MAIN)

    def test_free_cdi_annual_mirror_is_fallback_only(self):
        self.assertIn('https://observatoriodetaxas.tec.br/data/4389_history.json', MAIN)
        self.assertIn('if annual_series_id == 4389:', MAIN)
        self.assertIn('_fixed_income_cdi_mirror_annual_points(start, end)', MAIN)


if __name__ == '__main__':
    unittest.main()
