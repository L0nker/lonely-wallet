from pathlib import Path
import json

from app.market_overview import parse_currency_cards

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_favorite_quote_has_source_tooltip_without_caption_or_help_cursor():
    helper = block_after(HTML, 'function favoritePriceMarkup(', 'function favoriteMetricValue(')
    assert 'Tipo de cotação:' not in helper
    assert 'Fonte:' in helper
    assert 'Data e hora:' in helper
    assert 'data-hint=' in helper
    assert 'onmouseenter="showVariationMoneyTooltip' in helper
    assert 'favorite-asset-meta' not in helper
    styles = block_after(HTML, '<style id="v7-0-17-favorites-menu-market-loading">', '</style>')
    assert '.favorite-asset-price{cursor:default!important' in styles
    assert 'cursor:help' not in styles


def test_favorite_metrics_use_compact_shared_tracks_full_values_and_requested_colors():
    helper = block_after(HTML, 'function favoriteMetricsMarkup(', 'function openFavoriteSearchSuggestions(')
    assert "numeric>0?'positive':numeric<0?'negative':''" in helper
    assert "numeric<=1.5" in helper
    styles = block_after(HTML, '<style id="v7-0-17-favorites-menu-market-loading">', '</style>')
    assert 'grid-template-columns:subgrid!important' in styles
    assert 'padding:8px!important' in styles
    assert 'height:auto!important' in styles and 'min-height:0!important' in styles
    assert 'overflow:visible!important' in styles
    assert 'text-overflow:clip!important' in styles
    assert 'overflow-wrap:anywhere!important' in styles


def test_favorites_and_calculator_are_icon_shortcuts_not_navigation_tabs():
    nav = block_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert 'data-page="favoritos"' not in nav
    assert 'data-page="calculadora"' not in nav
    top = block_after(HTML, '<div class="topright" id="topActions">', '</div></header>')
    assert top.index('id="themeToggle"') < top.index('id="favoritesShortcut"') and 'id="calculatorShortcut"' not in top
    assert 'showPage(\'favoritos\')' in top and 'favorites-calculator-shortcut' in top
    show_page = block_after(HTML, 'function showPage(', "document.getElementById('nav').addEventListener")
    assert "const favoritesShortcut=document.getElementById('favoritesShortcut')" in show_page
    assert "['calculatorShortcut','calculadora']" not in show_page
    assert "const legacyCalculatorRoute=name==='calculadora';if(legacyCalculatorRoute)name='favoritos';" in show_page
    assert "setAttribute('aria-current','page')" in show_page


def test_commodities_icons_are_packaged_locally_with_a_valid_fallback():
    seed = json.loads((ROOT / 'app/data/commodities_seed.json').read_text(encoding='utf-8'))
    assert len(seed['items']) == 15
    for item in seed['items']:
        icon = str(item.get('icone') or '')
        assert icon.startswith('/static/market/commodities/')
        assert (ROOT / 'app' / icon.lstrip('/')).is_file()
    assert (ROOT / 'app/static/market/commodities/commodity-default.svg').is_file()
    snapshot = block_after(MAIN, 'def _market_overview_snapshot(', "@app.route('/api/mercado/<kind>')")
    assert "kind == 'commodities'" in snapshot
    assert "icon_path.is_file()" in snapshot


def test_currency_12m_parser_ui_and_yahoo_batch_fallback_are_source_grounded():
    sample = '''
    <div class="template-components-coin-card"><a href="https://investidor10.com.br/moedas/usd/">
    <div class="template-components-coin-symbol">$</div><h2 class="name">Dólar</h2><p class="ticker">USD</p>
    <img class="img-direction" src="/assets/front/images/seta-up.svg"><span class="variation">4,75</span><strong class="points">R$ 5,58</strong></a></div>
    <div class="template-components-coin-card"><a href="https://investidor10.com.br/moedas/chf/">
    <div class="template-components-coin-symbol">CHF</div><h2 class="name">Franco suíço</h2><p class="ticker">CHF</p>
    <img class="img-direction" src="/assets/front/images/seta-down.svg"><span class="variation">0,67</span><strong class="points">R$ 6,59</strong></a></div>
    '''
    rows = parse_currency_cards(sample)
    assert rows[0]['metrica']['variacao_12m'] == '+4,75'
    assert rows[1]['metrica']['variacao_12m'] == '-0,67'
    assert rows[1]['simbolo'] == 'CHF'
    assert "metrics.variacao_12m" in HTML
    assert "kind==='commodities'||kind==='moedas'" in HTML
    styles = block_after(HTML, '<style id="v7-0-17-requested-market-layout-fixes">', '</style>')
    assert 'data-symbol-length="3"' in styles and 'data-symbol-length="4"' in styles
    assert 'overflow:visible!important' in styles
    helper = block_after(MAIN, 'def _currency_yahoo_12m_variations(', 'def _currency_yahoo_12m_variation(')
    assert '/v7/finance/spark' in helper
    snapshot = block_after(MAIN, 'if kind == \'moedas\' and merged:', "timestamp = None")
    assert 'current_currency_map' in snapshot
    assert '_favorite_number(live_metrics.get(\'variacao_12m\')) is None' in snapshot
    assert "item['variacao_fonte'] = 'Yahoo Finance'" in snapshot
    assert "item['variacao_fonte'] = 'Investidor10'" in snapshot


def test_initial_loading_waits_for_dashboard_payload_and_empty_or_failed_pages_explain_state():
    boot = block_after(HTML, 'async function detectDashboardBoot()', 'function dashboardRetryDelay(')
    assert 'dashboardBootLoaderVisible=true' in boot
    assert 'setDashboardDataWait(' not in boot
    assert 'dashboardCacheWaitTimer' in HTML
    refresh = block_after(HTML, 'async function refresh(){', '\n\n\nfunction categoryKeyFromName')
    assert 'dashboardPayloadReady(state)' in refresh
    assert '},700)' in refresh
    assert '<body>' in HTML and '<body class="dashboard-wait-lock">' not in HTML
    assert 'showDashboardDataError' in HTML
    assert 'A consulta inicial falhou após três tentativas' in HTML
    allocation = block_after(HTML, 'function renderAllocationChart(){', 'function renderLaunchConsolidation(){')
    assert "showChartEmptyState('allocationChart'" in allocation
    patrimony = block_after(HTML, 'function renderPatrimonyDashboard(){', 'let returnPageInitialized')
    assert 'Nenhum ativo cadastrado para consolidar o patrimônio.' in patrimony
    launches = block_after(HTML, 'function renderOperationsByType(', 'function renderImportedBalances(')
    assert 'Nenhum lançamento cadastrado.' in launches
    market_loader = block_after(HTML, 'async function loadMarketOverviewPage(', '\n}\n\nconst assetRankingsState')
    assert 'catch(error){state.error=error.message' in market_loader
    assert 'renderMarketOverviewPage(kind)' in market_loader


def test_release_metadata_matches_v717():
    assert VERSION == CURRENT_VERSION
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    status = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert status['application_version'] == VERSION


def test_currency_seed_metrics_are_merged_per_field_before_api_fallback():
    snapshot = block_after(MAIN, 'def _market_overview_snapshot(', "@app.route('/api/mercado/<kind>')")
    assert "fallback_metrics = fallback.get('metrica')" in snapshot
    assert "live_metrics_payload = live.get('metrica')" in snapshot
    assert "item['metrica'] = {**fallback_metrics" in snapshot
    assert "item['variacao_fonte'] = 'Yahoo Finance'" in snapshot
    assert "item['variacao_fonte'] = 'Investidor10'" in snapshot
