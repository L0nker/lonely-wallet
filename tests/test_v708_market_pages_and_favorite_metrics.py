from pathlib import Path
import json
import re

from app.market_overview import parse_overview_cards, parse_currency_cards

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_indices_moedas_and_commodities_live_as_ordered_tabs_inside_rankings():
    nav = block_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert 'data-page="rankings"' in nav
    for retired in ('data-page="indices"', 'data-page="moedas"', 'data-page="commodities"', 'data-page="apis"'):
        assert retired not in nav
    tabs = block_after(HTML, '<div class="market-workspace-tabs"', '</div>')
    order = ['data-market-workspace-tab="rankings"', 'data-market-workspace-tab="commodities"',
             'data-market-workspace-tab="moedas"', 'data-market-workspace-tab="indices"']
    positions = [tabs.index(token) for token in order]
    assert positions == sorted(positions)
    assert 'id="marketWorkspace-commodities"' in HTML
    assert 'id="marketWorkspace-moedas"' in HTML
    assert 'id="marketWorkspace-indices"' in HTML
    assert 'function setMarketWorkspaceTab(' in HTML
    assert "if(['commodities','moedas','indices'].includes(name))" in HTML
    assert 'id="favoritesShortcut"' in HTML and 'id="calculatorShortcut"' not in HTML


def test_market_tabs_keep_refresh_status_sort_and_equal_width_grid():
    ranges = {
        'commodities': ('id="marketWorkspace-commodities"', 'id="marketWorkspace-moedas"'),
        'moedas': ('id="marketWorkspace-moedas"', 'id="marketWorkspace-indices"'),
        'indices': ('id="marketWorkspace-indices"', '</section>'),
    }
    for kind, (start, end) in ranges.items():
        page = block_after(HTML, start, end)
        assert f'id="{kind}RefreshButton"' in page
        assert f'id="{kind}Status"' in page
        assert f'id="{kind}Sort"' in page
        assert f'id="{kind}Cards"' in page
    styles = block_after(HTML, '.market-overview-toolbar{', '@media(max-width:1250px)')
    assert 'grid-template-columns:repeat(4,minmax(0,1fr))' in styles
    assert 'align-items:stretch' in styles
    assert '.market-overview-card{' in styles
    responsive = block_after(HTML, '@media(max-width:1250px)', 'body.light-theme .market-overview-card')
    assert 'repeat(3,minmax(0,1fr))' in responsive
    assert 'repeat(2,minmax(0,1fr))' in responsive
    assert 'grid-template-columns:minmax(0,1fr)' in responsive


def test_user_supplied_market_snapshots_are_packaged_as_fallback_data():
    indices = json.loads((ROOT / 'app/data/indices_seed.json').read_text(encoding='utf-8'))
    commodities = json.loads((ROOT / 'app/data/commodities_seed.json').read_text(encoding='utf-8'))
    moedas = json.loads((ROOT / 'app/data/currencies_seed.json').read_text(encoding='utf-8'))
    assert len(indices['items']) == 44
    assert len(commodities['items']) == 15
    assert len(moedas['items']) == 29
    assert indices['snapshot_at'].startswith('2026-12-02T15:31:05')
    assert commodities['snapshot_at'].startswith('2026-12-02T15:29:16')
    assert moedas['snapshot_at'].startswith('2026-12-02T16:18:44')
    assert all(item.get('nome') and item.get('metrica', {}).get('cotacao_texto') for item in moedas['items'])
    assert {item.get('ticker') for item in moedas['items']} >= {'USD', 'EUR', 'GBP', 'JPY', 'BRL'}
    assert all(item.get('nome') and item.get('href') for item in indices['items'])
    assert all(item.get('nome') and item.get('metrica', {}).get('cotacao_texto') for item in commodities['items'])
    for item in commodities['items']:
        icon = item.get('icone', '')
        assert icon.startswith('/static/market/commodities/')
        assert (ROOT / 'app' / icon.lstrip('/')).exists()
    assert (ROOT / 'app/static/market/indices.svg').is_file()


def test_market_page_parser_extracts_names_tickers_variation_prices_and_points():
    commodity_html = '''<a class="index-card" href="https://investidor10.com.br/commodities/ouro/">
      <img src="/images/ouro.svg"><h2 class="name">Ouro</h2><p class="ticker">GOLD</p>
      <p><span>Variação</span><strong class="variation">+12,50%</strong> nos últimos 12M</p>
      <p>Cotação: <strong>R$ 650,00</strong></p></a>'''
    index_html = '''<a class="index-card" href="https://investidor10.com.br/indices/ibovespa/">
      <img src="/images/ibov.svg"><h2 class="name">Ibovespa</h2><p class="ticker">IBOV</p>
      <p><strong class="variation">+8,40%</strong> nos últimos 12M</p>
      <p><strong class="points">Pontos: 170.000,00</strong></p></a>'''
    commodity = parse_overview_cards(commodity_html, 'commodities')[0]
    index = parse_overview_cards(index_html, 'indices')[0]
    currency_html = '''<div class="template-components-coin-card"><a href="https://investidor10.com.br/moedas/dolar/"><div class="template-components-coin-symbol">$</div><h2 class="name">DÓLAR</h2><p class="ticker">USD</p><span class="variation">+4,75%</span><strong class="points">R$ 5,58</strong></a></div>'''
    currency = parse_currency_cards(currency_html)[0]
    assert currency['ticker'] == 'USD' and currency['nome'] == 'DÓLAR'
    assert currency['simbolo'] == '$' and currency['metrica']['cotacao_texto'] == 'R$ 5,58'
    assert currency['metrica']['variacao_12m'] == '+4,75%'
    assert commodity['nome'] == 'Ouro' and commodity['ticker'] == 'GOLD'
    assert commodity['metrica']['variacao_12m'] == '+12,50%'
    assert commodity['metrica']['cotacao_texto'] == 'R$ 650,00'
    assert index['nome'] == 'Ibovespa' and index['ticker'] == 'IBOV'
    assert index['metrica']['variacoes'] == ['+8,40%']
    assert index['metrica']['pontos_texto'] == 'Pontos: 170.000,00'


def test_market_api_uses_external_html_with_persistent_stale_fallback_and_seeds():
    config = block_after(MAIN, 'MARKET_OVERVIEW_CONFIG = {', '\n\n\ndef _market_overview_seed')
    assert "'indices': {'url': 'https://investidor10.com.br/indices/'" in config
    assert "'moedas': {'url': 'https://investidor10.com.br/moedas/'" in config
    assert "'commodities': {'url': 'https://investidor10.com.br/commodities/'" in config
    snapshot = block_after(MAIN, 'def _market_overview_snapshot(', "@app.route('/api/mercado/<kind>')")
    for expected in ('_provider_get(', 'stale_ttl=30*86400', '_api_cache_row(cache_key)',
                     '_market_overview_seed(kind)', 'parse_overview_cards', 'parse_currency_cards',
                     'item[\'desatualizada\']', 'item[\'fallback\']'):
        assert expected in snapshot
    assert "@app.route('/api/mercado/<kind>')" in MAIN
    assert "cache_only = str(request.args.get('fallback')" in MAIN


def test_market_pages_auto_refresh_without_claiming_tick_by_tick_streaming():
    assert 'function marketOverviewSortValue(item,kind)' in HTML
    assert "ticker==='IPCA'?(variations[1]??variations[0])" in HTML
    assert "raw.match(/[+-]?\\d[\\d.,]*/)" in HTML
    assert "setInterval(()=>{const panel=document.getElementById('marketWorkspace-'+kind)||document.getElementById('page-'+kind);const workspace=document.getElementById('page-rankings');if(panel&& !panel.classList.contains('hidden')&&workspace&&!workspace.classList.contains('hidden'))loadMarketOverviewPage(kind,false);},60*1000)" in HTML
    assert 'não significa transmissão tick a tick' in HTML
    assert 'sem garantir transmissão tick a tick' in HTML
    assert 'Último dado salvo' in HTML


def test_favorites_persistent_cache_is_wallet_db_scoped_and_preserves_nonempty_values():
    assert 'def _favorite_memory_cache_key(tipo, ticker):' in MAIN
    memory_key = block_after(MAIN, 'def _favorite_memory_cache_key(', 'QUOTE_HISTORY_PATH =')
    assert 'active_scope_key()' in memory_key
    assert "str(tipo or '').lower()" in memory_key
    assert "str(ticker or '').upper()" in memory_key
    schema = block_after(MAIN, 'CREATE TABLE IF NOT EXISTS favorite_market_cache', 'CREATE TABLE IF NOT EXISTS')
    assert 'PRIMARY KEY(tipo,ticker)' in schema
    assert 'payload_json TEXT NOT NULL' in schema
    getter = block_after(MAIN, 'def _favorite_market_cache_get(', 'def _favorite_market_cache_store(')
    writer = block_after(MAIN, 'def _favorite_market_cache_store(', 'def _favorite_number(')
    assert 'db().execute(' in getter and 'payload_json' in getter
    assert 'old = _favorite_market_cache_get(tipo, ticker)' in writer
    assert 'value not in (None, \'\', [], {})' in writer
    assert "merged['cotacao_disponivel'] = True" in writer
    assert 'ON CONFLICT(tipo,ticker) DO UPDATE' in writer


def test_favorites_get_returns_cached_snapshots_before_a_new_quote_arrives():
    route = block_after(MAIN, "@app.route('/api/favoritos', methods=['GET', 'POST', 'DELETE'])", "@app.route('/api/favoritos/cotacoes')")
    assert 'LEFT JOIN favorite_market_cache' in route
    assert 'c.payload_json AS cache_json' in route
    assert "item['cache_quote'] = json.loads(row['cache_json'])" in route
    quote = block_after(MAIN, 'def _favorite_asset_quote_snapshot(', "@app.route('/api/mercado/<kind>')")
    assert '_favorite_market_cache_get(tipo, ticker)' in quote
    assert "persisted.get('cotacao')" in quote
    assert "result['cotacao_disponivel'] = True" in quote
    assert "result['desatualizada'] = True" in quote


def test_favorite_metrics_are_configured_for_each_requested_asset_class():
    markup = block_after(HTML, 'function favoriteMetricsMarkup(', 'function openFavoriteSearchSuggestions(')
    for label in ('Variação (12M)', 'P/L', 'P/VP', 'DY', 'Liquidez diária',
                  'Capitalização', 'Variação (60M)', 'Valor em Reais',
                  'Variação (24H)'):
        assert label in markup
    assert "['acao','stocks','bdr','reit'].includes(tipo)" in markup
    assert "tipo==='fii'" in markup
    assert "['etf','internacional'].includes(tipo)" in markup
    assert "tipo==='cripto'" in markup


def test_favorite_indicators_fetch_history_and_fundamentals_without_statements():
    indicators = block_after(MAIN, 'def _favorite_asset_indicators(', 'def _favorite_asset_quote_snapshot(')
    for marker in ("tipo in ('stocks', 'reit')", "tipo == 'cripto'", "tipo == 'fii'",
                   "_brapi_v2_stock_modules(ticker, False)", "_favorite_history_variation(history, 365)",
                   "_favorite_history_variation(history, 365 * 5", "'liquidez_diaria'", "'capitalizacao'"):
        assert marker in indicators
    assert 'include_statements' not in indicators


def test_crypto_value_in_reais_requires_brl_or_a_validated_usd_brl_quote():
    fx = block_after(MAIN, 'def _favorite_usd_brl_rate(', 'def _favorite_asset_indicators(')
    assert "'https://query1.finance.yahoo.com/v8/finance/chart/BRL=X'" in fx
    assert 'rate > 20' in fx
    snapshot = block_after(MAIN, 'def _favorite_asset_quote_snapshot(', "@app.route('/api/mercado/<kind>')")
    assert "if tipo == 'cripto':" in snapshot
    assert "metrics['valor_reais'] = None" in snapshot
    assert "metrics['capitalizacao_moeda'] = 'BRL'" in snapshot
    markup = block_after(HTML, 'function favoriteMetricsMarkup(', 'function openFavoriteSearchSuggestions(')
    assert "m.valor_reais" in markup
    assert "m.capitalizacao_moeda==='BRL'?m.capitalizacao:null" in markup


def test_release_metadata_matches_current_build_and_chart():
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    chart = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert VERSION == '7.0.31'
    assert 'version: "7.0.31"' in compose
    assert compose.count('v=7.0.31') == 2
    assert chart['application_version'] == VERSION
