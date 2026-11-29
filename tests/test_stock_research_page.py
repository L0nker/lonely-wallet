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

    def test_fii_backend_modules_remain_available_but_detail_page_is_compact(self):
        self.assertIn("_variable_brapi_url('v2/fii/list')", MAIN)
        for endpoint in ("'indicators': (base + 'indicators'", "'properties': (base + 'properties'", "'reports': (base + 'reports'", "'portfolio': (base + 'portfolio'", "'dividends': (base + 'dividends'", "'historical': (base + 'historical'"):
            self.assertIn(endpoint, MAIN)
        detail = HTML[HTML.index('id="stockDetailView"'):HTML.index('</div>\n</section>', HTML.index('id="stockDetailView"'))]
        self.assertIn('id="stockQuoteStats"', detail)
        self.assertIn('id="stockHistoryChart"', detail)
        self.assertIn('id="stockPerformancePanel"', detail)
        self.assertIn('id="stockBazinSection"', detail)
        self.assertIn('id="stockGrahamSection"', detail)
        self.assertIn('id="stockFiiInfoSection"', detail)
        self.assertNotIn('id="stockFiiSections"', detail)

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

    def test_consulta_detail_contains_only_quote_chart_performance_and_bazin(self):
        start = HTML.index('id="stockDetailView"')
        end = HTML.index('</div>\n</section>', start)
        detail = HTML[start:end]
        for element_id in ('stockCompanyName', 'stockQuoteStats', 'stockHistoryChart', 'stockPerformancePanel', 'stockBazinSection', 'stockGrahamSection', 'stockFiiInfoSection'):
            self.assertIn(f'id="{element_id}"', detail)
        for element_id in ('stockIndicators', 'stockFiiSections', 'stockDividendsPanel', 'stockSourceDataPanel', 'stockExtraFieldsPanel', 'stockWarnings'):
            self.assertNotIn(f'id="{element_id}"', detail)
        self.assertIn('function stockRenderChart(data)', HTML)
        self.assertIn('function stockRenderBazin(data)', HTML)
        self.assertIn('function stockRenderGraham(data)', HTML)
        self.assertIn('Math.sqrt(22.5*eps*vpa)', HTML)
        self.assertIn('function stockRenderFiiInfo(data)', HTML)
        for label in ('Razão Social','Público-alvo','Mandato','Vacância','Número de cotistas','Cotas emitidas','Valor patrimonial p/ cota','Último rendimento'):
            self.assertIn(label, HTML)

    def test_fii_has_yahoo_quote_history_and_dividend_fallback_when_brapi_is_limited(self):
        self.assertIn("symbol + '.SA'", MAIN)
        self.assertIn('_variable_yahoo_search(tipo, termo)', MAIN)
        self.assertIn("if not ticker.endswith('.SA') or quote_type not in", MAIN)
        self.assertIn("events': 'div,splits'", MAIN)
        self.assertIn("normalize_yahoo_chart(yahoo_payload or {}, yahoo_symbol)", MAIN)
        self.assertIn("'provider': 'brapi + Yahoo Finance' if yahoo_fallback_used else 'brapi'", MAIN)
        self.assertIn('priceToNavCalculated', MAIN)
        self.assertIn('P/VP (calculado)', HTML)

    def test_fii_ranking_has_curated_fallback_without_claiming_volume_rank(self):
        self.assertIn("('HGLG11','Pátria Log')", MAIN)
        self.assertIn("'provider': 'Lista de referência'", MAIN)
        self.assertIn("ranking_kind = 'destaques'", MAIN)
        self.assertIn("ranking_kind = 'investors'", MAIN)
        self.assertIn("ranking_kind = 'volume'", MAIN)
        self.assertIn("group.ranking==='investors'?'Maior número de cotistas'", HTML)
        self.assertIn("if key == 'etf' and 'internacional' in b3_groups", MAIN)
        self.assertIn("if ranking_kind == 'destaques' and any(item.get('provider') == 'Lista de referência' for item in items)", MAIN)

    def test_bazin_is_action_only_and_uses_server_calculation(self):
        self.assertIn('calculate_bazin(dividends or []', MAIN)
        self.assertIn('MÉTODO BAZIN', HTML.upper())
        self.assertIn("const average=stockNum(base.average_annual_dividend)", HTML)
        self.assertIn('paymentDate', (ROOT / 'app' / 'stock_data.py').read_text(encoding='utf-8'))

    def test_chart_period_change_fetches_selected_range_and_updates_only_chart(self):
        fn = HTML[HTML.index('async function updateStockHistoryOnly'):HTML.index('async function submitStockSearch', HTML.index('async function updateStockHistoryOnly'))]
        self.assertIn('/historico?range=', fn)
        self.assertIn('encodeURIComponent(range)', fn)
        self.assertIn('stockRenderChart(stockCurrentData)', fn)
        self.assertNotIn('location.reload', fn)
        self.assertNotIn('loadStockDetail(', fn)
        self.assertNotIn('stockHistoryCoversRange', fn)
        for value in ('1mo', '3mo', '6mo', '1y', '5y', 'max'):
            self.assertIn(f'data-stock-range=\"{value}\"', HTML)
        self.assertIn('def _variable_history_needs_long_fallback', MAIN)
        history_route = MAIN[MAIN.index("@app.route('/api/consulta-ativos/<tipo>/<ticker>/historico')"):MAIN.index("@app.route('/api/consulta-ativos/<tipo>/<ticker>')", MAIN.index("@app.route('/api/consulta-ativos/<tipo>/<ticker>/historico')"))]
        self.assertGreaterEqual(history_route.count('_variable_history_needs_long_fallback(history, period)'), 3)
        self.assertIn("symbol + '-USD'", history_route)
        self.assertIn("'events': 'div,splits'", MAIN)

    def test_portfolio_ticker_opens_investidor10(self):
        self.assertIn('investidor10AssetUrl(i.ticker,i.tipo)', HTML)
        self.assertIn('investidor10AssetUrl(item.ticker,item.tipo)', HTML)
        self.assertIn('target=\"_blank\" rel=\"noopener noreferrer\"', HTML)
        self.assertIn('data-hint=\"Abrir no Investidor10', HTML)
        self.assertIn('function investidor10AssetUrl(ticker,type)', HTML)
        for route in ('acoes', 'fiis', 'etfs', 'bdrs', 'stocks', 'reits', 'criptomoedas'):
            self.assertIn(route, HTML)
        self.assertIn("if(action==='fundamentals')", HTML)
        action = HTML[HTML.index("if(action==='fundamentals')"):HTML.index("if(action==='delete')", HTML.index("if(action==='fundamentals')"))]
        self.assertIn("window.open(url,'_blank','noopener,noreferrer')", action)
        self.assertNotIn('openAssetResearch(ticker,item.tipo)', action)

    def test_main_navigation_uses_real_links_for_middle_click_and_new_tabs(self):
        nav = HTML[HTML.index('<nav class="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav"')) + 6]
        self.assertIn('<a class="active" href="/?page=resumo"', nav)
        self.assertEqual(nav.count('<a '), 8)
        self.assertIn("if(event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;", HTML)
        self.assertIn("window.addEventListener('popstate'", HTML)
        self.assertIn("new URLSearchParams(window.location.search).get('page')", HTML)
        self.assertNotIn('<button data-page=', nav)

    def test_my_proventos_ticker_opens_market_page_in_another_tab(self):
        section = HTML[HTML.index('function renderProventosDashboard'):HTML.index('let myProvPeriod=', HTML.index('function renderProventosDashboard'))]
        self.assertIn('investidor10AssetUrl(ticker,assetType)', section)
        self.assertIn('target="_blank" rel="noopener noreferrer"', section)

    def test_investidor10_style_cards_and_adjusted_total_return_are_used(self):
        self.assertIn("['Cotação'", HTML)
        self.assertIn("['Variação (12M)'", HTML)
        self.assertIn("['P/L'", HTML)
        self.assertIn("['P/VP'", HTML)
        self.assertIn("['DY (12M)'", HTML)
        self.assertIn("Liquidez diária estimada", HTML)
        performance = (ROOT / 'app' / 'stock_performance.py').read_text(encoding='utf-8')
        self.assertIn('total_return_adjusted', performance)
        self.assertIn('adjusted_close_available', performance)
        self.assertIn('proventos e eventos societários', performance)
        self.assertIn("'price-only-v3'", MAIN)

    def test_wallet_light_theme_and_username_alignment_regressions_remain(self):
        self.assertIn('body.light-theme .wallet-picker-trigger', HTML)
        self.assertIn('#securityUsernameEditor>.field input', HTML)
        self.assertIn('align-items:center;min-height:34px;height:34px', HTML)

    def test_readme_documents_variable_asset_scope_and_limits(self):
        self.assertIn('### 7. Consulta de ativos', README)
        self.assertIn('Método Bazin', README)
        self.assertIn('FIIs', README)
        self.assertIn('não inclui Renda Fixa, Tesouro Direto nem fundos genéricos', README)

    def test_b3_search_uses_name_search_endpoint_and_fallbacks(self):
        self.assertIn("_variable_brapi_url('quote/list')", MAIN)
        self.assertIn("params['search'] = str(query)[:80]", MAIN)
        self.assertIn("_variable_yahoo_search(tipo, termo)", MAIN)
        self.assertIn("finite_number", MAIN.split('from app.stock_data import (', 1)[1].split(')', 1)[0])
        self.assertIn("r'[A-Z0-9]{4,6}\\d{1,2}'", MAIN)
        self.assertIn("r'[A-Z0-9]{4,6}\\d{2}'", MAIN)

    def test_ranking_has_static_visible_fallback_for_provider_outage(self):
        panel = HTML[HTML.index('id="stockRankingGroups"'):HTML.index('id="stockRankingUpdated"')]
        for ticker in ('PETR4', 'HGLG11', 'IVVB11', 'AAPL34', 'AAPL', 'O', 'BTC'):
            self.assertIn(f'data-stock-ticker="{ticker}"', panel)
        self.assertIn("stockRenderRankingGroups(fallback)", HTML)
        self.assertIn('Lista de referência', HTML)

    def test_performance_table_and_inflation_sources_are_included(self):
        performance = (ROOT / 'app' / 'stock_performance.py').read_text(encoding='utf-8')
        for label in ('1 mês', '3 meses', '1 ano', '2 anos', '5 anos', '10 anos'):
            self.assertIn(label, HTML)
        self.assertIn('Rentabilidade Real', HTML)
        self.assertIn("/rentabilidade", MAIN)
        self.assertIn("_sidra_ipca_monthly()", MAIN)
        self.assertIn("_us_cpi_monthly()", MAIN)
        self.assertIn('IPCA mensal', performance)
        self.assertIn('Missing observations are not interpolated', performance)

    def test_login_username_input_is_centered_like_pin(self):
        auth = (ROOT / 'app' / 'templates' / 'auth.html').read_text(encoding='utf-8')
        self.assertIn('.field input#username,.field input[name="username"],.field input.pin{text-align:center!important', auth)
        self.assertIn('id="username" name="username"', auth)
        self.assertIn('text-align:center;text-align-last:center;direction:ltr', auth)

    def test_v6124_fixes_fii_date_error_and_exposes_all_modules_and_logos(self):
        imports = MAIN.split('from app.stock_data import (', 1)[1].split(')', 1)[0]
        self.assertIn('normalize_stock_date', imports)
        self.assertIn("public_catalog, public_catalog_stale, public_catalog_error = _variable_quote_list('fii', symbol, 1)", MAIN)
        self.assertIn('stockRenderExtraFields(data)', HTML)
        self.assertIn('function stockFlattenProviderFields(', HTML)
        self.assertIn('quote_summary', MAIN)
        self.assertIn("'fund_holdings': 'topHoldings'", MAIN)
        self.assertIn("module_status = (result.get('fii')", MAIN)
        self.assertIn('stock-ranking-logo', HTML)
        self.assertIn('icons.brapi.dev/icons/${encodeURIComponent(ticker)}.svg', HTML)
        self.assertIn('stockSourceStatusTable', HTML)
        self.assertIn('data.source_status?.yahoo_modules', HTML)

    def test_version_is_consistent(self):
        self.assertEqual((ROOT / 'VERSION').read_text(encoding='utf-8').strip(), '6.1.29')
        compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn('version: "6.1.29"', compose)
        self.assertIn('v=6.1.29', compose)


if __name__ == '__main__':
    unittest.main()
