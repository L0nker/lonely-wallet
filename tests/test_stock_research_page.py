from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


class VariableAssetResearchContractTests(unittest.TestCase):
    def test_navigation_places_variable_asset_research_before_apis(self):
        nav = HTML[HTML.index('<nav class="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav"')) + 6]
        self.assertLess(nav.index('data-page="consulta-ativos"'), nav.index('data-page="apis"'))
        self.assertIn('id="page-consulta-ativos"', HTML)
        self.assertIn('Consulta de ativos', HTML)

    def test_only_variable_income_types_are_offered(self):
        selector = HTML[HTML.index('id="stockAssetType"'):HTML.index('</select>', HTML.index('id="stockAssetType"'))]
        for value in ('acao', 'fii', 'etf', 'internacional', 'bdr', 'stocks', 'reit', 'cripto'):
            self.assertIn(f'value="{value}"', selector)
        self.assertNotIn('renda_fixa', selector)
        self.assertNotIn('tesouro', selector)

    def test_ranking_is_default_and_detail_placeholder_hidden(self):
        self.assertIn('id="stockRankingPanel" class="panel stock-ranking-panel"', HTML)
        self.assertIn('id="stockDetailState" class="panel stock-detail-state hidden"', HTML)
        self.assertIn("if(hasQuery){stockCurrentTicker='';stockCurrentData=null", HTML)
        self.assertIn('function returnToStockRanking()', HTML)

    def test_fii_modules_are_separate_and_have_dedicated_details(self):
        self.assertIn("_variable_brapi_url('v2/fii/list')", MAIN)
        for endpoint in ("'indicators': (base + 'indicators'", "'properties': (base + 'properties'", "'reports': (base + 'reports'", "'portfolio': (base + 'portfolio'", "'dividends': (base + 'dividends'", "'historical': (base + 'historical'"):
            self.assertIn(endpoint, MAIN)
        self.assertIn('id="stockFiiSections"', HTML)
        for label in ('P/VP', 'Dividend Yield', 'Cotistas', 'Vacância', 'Composição da carteira'):
            self.assertIn(label, HTML)

    def test_fii_queries_extended_history_annual_and_audited_financial_modules(self):
        for endpoint in ("'indicators_history': (base + 'indicators/history'", "'properties_history': (base + 'properties/history'", "'portfolio_history': (base + 'portfolio/history'", "'annual_reports': (base + 'annual-reports'", "'financials': (base + 'financials'" ):
            self.assertIn(endpoint, MAIN)
        self.assertIn("'startDate': '2016-01-01'", MAIN)
        self.assertIn("'startDate': '2000-01-01'", MAIN)
        self.assertIn("paginated_keys = {'reports': 'reports', 'annual_reports': 'reports', 'financials': 'financials'}", MAIN)
        self.assertIn("status['recordsReturned'] = len(all_rows)", MAIN)

    def test_fii_public_access_fallback_survives_basic_plan_token(self):
        self.assertIn("if symbol in ('HGLG11', 'MXRF11') and headers", MAIN)
        self.assertIn("public_payload, public_stale, public_error = _variable_market_response(", MAIN)
        self.assertIn("'Sem token · cobertura pública'", MAIN)
        self.assertIn("quote_auth_fallback = 'Sem token · cobertura pública'", MAIN)

    def test_fii_frontend_displays_all_modules_and_raw_provider_payload(self):
        for element_id in ('stockFiiMonthlyReports', 'stockFiiIndicatorsHistory', 'stockFiiPropertiesHistory', 'stockFiiPortfolioHistory', 'stockFiiAnnualReports', 'stockFiiFinancials', 'stockFiiModuleStatus', 'stockSourceDataContent'):
            self.assertIn(f'id="{element_id}"', HTML)
        self.assertIn('function stockDynamicTable(', HTML)
        self.assertIn('function stockRenderSourceData(', HTML)
        self.assertIn('Exibir payload integral da(s) fonte(s)', HTML)
        self.assertIn("stockRenderSourceData(data)", HTML)
        self.assertNotIn('rows.slice(0,40)', HTML)
        self.assertNotIn('rows.slice(0,30)', HTML)
        self.assertNotIn('financialAssets,...fundHoldings].slice', HTML)

    def test_fii_has_yahoo_quote_history_and_dividend_fallback_when_brapi_is_limited(self):
        self.assertIn("symbol + '.SA'", MAIN)
        self.assertIn("_variable_yahoo_search('fii', termo)", MAIN)
        self.assertIn("if not ticker.endswith('.SA'):", MAIN)
        self.assertIn("events': 'div,splits'", MAIN)
        self.assertIn("normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol)", MAIN)
        self.assertIn("'provider': 'brapi + Yahoo Finance' if yahoo_fallback_used else 'brapi'", MAIN)
        self.assertIn('priceToNavCalculated', MAIN)
        self.assertIn('P/VP (calculado)', HTML)

    def test_fii_ranking_has_curated_fallback_without_claiming_volume_rank(self):
        self.assertIn("('HGLG11', 'Pátria Log')", MAIN)
        self.assertIn("'provider': 'Lista de referência'", MAIN)
        self.assertIn("ranking_kind = ('investors' if key == 'fii' else 'volume')", MAIN)
        self.assertIn("group.ranking==='investors'?'Maior número de cotistas'", HTML)
        self.assertIn("if key == 'internacional' or any(item.get('provider') == 'Lista de referência' for item in items)", MAIN)

    def test_bazin_is_action_only_and_uses_server_calculation(self):
        self.assertIn('calculate_bazin(normalized.get(\'dividends\')', MAIN)
        self.assertIn('MÉTODO BAZIN', HTML.upper())
        self.assertIn("const average=stockNum(base.average_annual_dividend)", HTML)
        self.assertIn('paymentDate', (ROOT / 'app' / 'stock_data.py').read_text(encoding='utf-8'))

    def test_chart_period_change_only_fetches_history_endpoint(self):
        fn = HTML[HTML.index('async function updateStockHistoryOnly'):HTML.index('function submitStockSearch', HTML.index('async function updateStockHistoryOnly'))]
        self.assertIn('/historico?range=', fn)
        self.assertIn('stockRenderChart(stockCurrentData)', fn)
        self.assertNotIn('location.reload', fn)
        self.assertNotIn('loadStockDetail(', fn)

    def test_portfolio_ticker_has_custom_tooltip_and_internal_navigation(self):
        self.assertIn('openAssetResearch(${jsArg(i.ticker)},${jsArg(i.tipo)})', HTML)
        self.assertIn('data-hint="Abrir Consulta de ativos', HTML)
        self.assertNotIn('investidor10.com.br', HTML)
        self.assertIn("if(action==='fundamentals')", HTML)
        self.assertNotIn('window.open(investor10Url', HTML)

    def test_wallet_light_theme_and_username_alignment_regressions_remain(self):
        self.assertIn('body.light-theme .wallet-picker-trigger', HTML)
        self.assertIn('#securityUsernameEditor>.field input', HTML)
        self.assertIn('align-items:center;min-height:34px;height:34px', HTML)

    def test_readme_documents_variable_asset_scope_and_limits(self):
        self.assertIn('### 7. Consulta de ativos', README)
        self.assertIn('Método Bazin', README)
        self.assertIn('FIIs', README)
        self.assertIn('não inclui Renda Fixa, Tesouro Direto nem fundos genéricos', README)

    def test_version_is_consistent(self):
        self.assertEqual((ROOT / 'VERSION').read_text(encoding='utf-8').strip(), '6.1.21')
        compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn('version: "6.1.21"', compose)
        self.assertIn('v=6.1.21', compose)


if __name__ == '__main__':
    unittest.main()
