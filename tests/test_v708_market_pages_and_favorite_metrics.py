from pathlib import Path
import json
import re

from app.market_overview import parse_overview_cards, parse_currency_cards, parse_favorite_asset_quote

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_market_hub_tabs_keep_requested_order_and_legacy_routes():
    nav = block_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert 'data-page="rankings"' in nav
    assert 'data-page="indices"' not in nav
    assert 'data-page="moedas"' not in nav
    assert 'data-page="commodities"' not in nav
    assert 'data-page="apis"' not in nav
    hub = block_after(HTML, '<div class="market-hub-tabs"', '</div>')
    order = ['data-market-hub-tab="rankings"', 'data-market-hub-tab="commodities"',
             'data-market-hub-tab="moedas"', 'data-market-hub-tab="indices"']
    positions = [hub.index(token) for token in order]
    assert positions == sorted(positions)
    assert '<div id="page-indices" class="market-hub-panel' in HTML
    assert '<div id="page-moedas" class="market-hub-panel' in HTML
    assert '<div id="page-commodities" class="market-hub-panel' in HTML
    for old in ("commodities:'commodities'", "moedas:'moedas'", "indices:'indices'"):
        assert old in HTML
    assert "const legacyMarketPageTabs=" in HTML
    assert "name==='apis'" in HTML and "name='seguranca'" in HTML


def test_market_pages_have_status_sort_and_equal_width_grid():
    next_page = {'commodities': 'moedas', 'moedas': 'indices', 'indices': 'favoritos'}
    for kind in ('commodities', 'moedas', 'indices'):
        end_marker = f'<div id="page-{next_page[kind]}"' if next_page[kind] != 'favoritos' else '<section id="page-favoritos"'
        page = block_after(HTML, f'<div id="page-{kind}"', end_marker)
        assert f'id="{kind}RefreshButton"' not in page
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


def test_market_parsers_reject_javascript_and_untrusted_external_urls():
    malicious_index = '''<a class="index-card" href="javascript:alert(1)">
      <img src="javascript:alert(2)"><h2 class="name">Índice falso</h2><p class="ticker">BAD</p></a>'''
    external_index = '''<a class="index-card" href="https://attacker.example/market/">
      <h2 class="name">Índice externo</h2><p class="ticker">BAD</p></a>'''
    malicious_currency = '''<div class="template-components-coin-card">
      <a href="data:text/html,<script>alert(1)</script>">
      <div class="template-components-coin-symbol">$</div><h2 class="name">DÓLAR</h2>
      <p class="ticker">USD</p></a></div>'''
    assert parse_overview_cards(malicious_index, 'indices') == []
    assert parse_overview_cards(external_index, 'indices') == []
    assert parse_currency_cards(malicious_currency) == []

    safe_index = '''<a class="index-card" href="/indices/ibovespa/">
      <img src="javascript:alert(3)"><h2 class="name">Ibovespa</h2><p class="ticker">IBOV</p></a>'''
    parsed = parse_overview_cards(safe_index, 'indices')[0]
    assert parsed['href'] == 'https://investidor10.com.br/indices/ibovespa/'
    assert parsed['icone'] == ''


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
    assert 'setInterval(()=>{if(!document.getElementById(\'page-\'+kind)?.classList.contains(\'hidden\'))loadMarketOverviewPage(kind);},60*1000)' in HTML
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


def test_release_metadata_is_v709_and_compose_and_chart_match():
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    chart = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert VERSION == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    assert chart['application_version'] == VERSION


def test_investidor10_quote_parser_reads_headline_price_without_inventing_a_timestamp():
    html = """
    <h1>ITAU SA</h1>
    <nav>Cotação Indicadores Checklist Dividendos Comparador Sobre Receita Resultados Discussão</nav>
    <section><span>Cotação</span><strong>R$ 12,43 1,58%</strong></section>
    <section><strong>VARIAÇÃO (12M)</strong><span>7,70%</span></section>
    <p>Cotação ITSA4 COTAÇÃO ITSA4</p>
    """
    parsed = parse_favorite_asset_quote(html, "acao", "ITSA4")
    assert parsed["price"] == 12.43
    assert parsed["currency"] == "BRL"
    assert parsed["source"] == "Investidor10"
    assert parsed["change_percent"] == 1.58
    assert "quoteLastUpdated" not in parsed


def test_investidor10_quote_parser_rejects_wrong_ticker_and_unlabelled_price():
    assert parse_favorite_asset_quote(
        "<h1>ITSA4</h1><p>R$ 12,43</p>", "acao", "ITUB4"
    ) == {}
    assert parse_favorite_asset_quote(
        "<h1>ITSA4</h1><p>Preço R$ 12,43</p>", "acao", "ITSA4"
    ) == {}


