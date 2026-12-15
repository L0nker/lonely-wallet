from pathlib import Path
import ast
import json
import re

from app.stock_data import finite_number

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
TREE = ast.parse(MAIN)


def block_after(source, start, end):
    start_index = source.index(start)
    end_index = source.index(end, start_index + len(start))
    return source[start_index:end_index]


def load_pure_helpers(*names):
    selected = [node for node in TREE.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    namespace = {
        'finite_number': finite_number,
        're': re,
        'FAVORITES_QUOTE_CACHE_TTL': 300,
        'FAVORITES_INCOMPLETE_CACHE_TTL': 120,
    }
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(ROOT / 'app/main.py'), 'exec'), namespace)
    return namespace


HELPERS = load_pure_helpers('_favorite_number', '_favorite_pick_number',
                             '_favorite_required_metric_keys', '_favorite_metrics_complete',
                             '_favorite_snapshot_cache_ttl')
_favorite_metrics_complete = HELPERS['_favorite_metrics_complete']
_favorite_snapshot_cache_ttl = HELPERS['_favorite_snapshot_cache_ttl']
_favorite_pick_number = HELPERS['_favorite_pick_number']


def test_search_price_seed_is_never_considered_a_completed_favorites_snapshot():
    seed = {
        'cache_only': True,
        'cotacao_disponivel': True,
        'cotacao': 44.28,
        'indicadores': {},
    }
    assert _favorite_snapshot_cache_ttl('acao', seed) == 0


def test_incomplete_favorites_indicators_retry_before_full_quote_cache_expires():
    partial = {'cotacao': 19.57, 'indicadores': {'indicadores_versao': 2, 'variacao_12m': 4.2}}
    complete = {
        'cotacao': 19.57,
        'indicadores': {
            'indicadores_versao': 2, 'variacao_12m': 4.2, 'pl': 8.1, 'pvp': 1.15, 'dy': 5.7,
        },
    }
    assert not _favorite_metrics_complete('acao', partial['indicadores'])
    assert _favorite_snapshot_cache_ttl('acao', partial) == 120
    assert _favorite_metrics_complete('acao', complete['indicadores'])
    assert _favorite_snapshot_cache_ttl('acao', {'cotacao': 19.57, 'indicadores': {
        'variacao_12m': 4.2, 'pl': 8.1, 'pvp': 1.15, 'dy': 5.7,
    }}) == 0  # v7.0.8 cache must be refreshed once
    assert _favorite_snapshot_cache_ttl('acao', complete) == 300


def test_favorite_metrics_completeness_matches_each_asset_class():
    expected = {
        'acao': {'variacao_12m': 2, 'pl': 8, 'pvp': 1.2, 'dy': 4},
        'stocks': {'variacao_12m': 2, 'pl': 8, 'pvp': 1.2, 'dy': 4},
        'bdr': {'variacao_12m': 2, 'pl': 8, 'pvp': 1.2, 'dy': 4},
        'reit': {'variacao_12m': 2, 'pl': 8, 'pvp': 1.2, 'dy': 4},
        'fii': {'variacao_12m': 2, 'liquidez_diaria': 250000, 'pvp': 1.2, 'dy': 8},
        'etf': {'capitalizacao': 1_000_000, 'variacao_12m': 2, 'variacao_60m': 10, 'dy': 3},
        'internacional': {'capitalizacao': 1_000_000, 'variacao_12m': 2, 'variacao_60m': 10, 'dy': 3},
        'cripto': {'valor_reais': 300000, 'capitalizacao': 1_000_000, 'variacao_24h': 1.2, 'variacao_12m': 30},
    }
    for kind, indicators in expected.items():
        assert _favorite_metrics_complete(kind, indicators), kind
        assert not _favorite_metrics_complete(kind, {}), kind


def test_nested_provider_metric_rows_are_extracted_without_losing_their_value():
    payload = [{
        'records': [
            {'name': 'priceToBook', 'value': {'raw': 1.37, 'fmt': '1.37'}},
            {'key': 'trailingPE', 'value': {'raw': 8.42}},
        ]
    }]
    assert _favorite_pick_number(payload, ('priceToBook', 'pvp')) == (1.37, 'priceToBook')
    assert _favorite_pick_number(payload, ('trailingPE', 'priceEarnings')) == (8.42, 'trailingPE')


def test_favorite_indicator_fallback_uses_b3_catalog_and_five_year_history():
    main = (ROOT / 'app/main.py').read_text(encoding='utf-8')
    start = main.index('def _favorite_asset_indicators(')
    end = main.index('def _favorite_required_metric_keys(', start)
    block = main[start:end]
    assert "tipo in ('acao', 'bdr', 'etf', 'internacional', 'fii')" in block
    assert "ticker + '.SA'" in block
    assert '_yahoo_market_detail(tipo, yahoo_symbol, \'5y\')' in block
    assert '_variable_quote_list(tipo, ticker, 1)' in block
    assert "'marketCap': catalog_value" in block
    assert "365 * 5, tolerance_days=180" in block
    assert 'include_statements' not in block


def test_moedas_seed_contains_only_public_currency_card_data():
    seed = json.loads((ROOT / 'app/data/currencies_seed.json').read_text(encoding='utf-8'))
    assert seed['source'] == 'Investidor10'
    assert len(seed['items']) == 29
    assert all(item.get('nome') and item.get('ticker') and item.get('href') for item in seed['items'])
    assert all(item.get('metrica', {}).get('cotacao_texto') for item in seed['items'])
    # The source HTML and its embedded account/session data must not be packaged.
    assert not (ROOT / 'app/data/Texto colado(9).txt').exists()
    assert not (ROOT / 'app/data/Downloads(3).zip').exists()


def test_commodities_icons_have_theme_aware_contrast_in_dark_and_light_modes():
    html = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
    assert '.market-overview-card--commodity .market-overview-icon-tile' in html
    assert "this.src='/static/market/commodities/commodity-default.svg'" in html
    assert (ROOT / 'app/static/market/commodities/commodity-default.svg').is_file()
    assert '.market-overview-card--commodity .market-overview-icon-tile img' in html
    assert 'object-fit:contain!important' in html


def test_favorites_quotes_endpoint_processes_one_asset_per_server_side_batch():
    route = block_after(MAIN, "@app.route('/api/favoritos/cotacoes')", "@app.route('/api/consulta-ativos/ranking')")
    assert "request.args.get('offset', 0)" in route
    assert "request.args.get('limit', 1)" in route
    assert "min(1, max(1" in route
    assert 'LIMIT ? OFFSET ?' in route
    assert "_favorite_asset_quote_worker(row, force_refresh=force_refresh)" in route
    assert "for row in rows" in route
    assert 'has_more=next_offset < total' in route


def test_favorites_frontend_refreshes_quotes_and_indicators_progressively():
    block = block_after(HTML, 'function applyFavoriteQuoteBatch(', 'async function searchFavoriteAssets(')
    assert 'const batchSize=1' in block
    assert 'favoritePageState.quoteCursor' in block
    assert 'next_offset' in block
    assert 'setTimeout(resolve,180)' in block
    assert 'const batchSize=1' in block
    assert 'renderFavoriteGroups()' in block
    assert 'Atualizando cotações e indicadores:' in block
    assert 'Carregando 1 ativo por vez' in block
    # Existing valid metrics survive later partial or empty provider responses.
    assert "if(value!==null&&value!==undefined&&value!==''" in block


def test_favorites_progress_status_is_accessible_and_not_mixed_with_search_status():
    assert 'id="favoriteQuotesProgress"' in HTML
    assert 'role="status" aria-live="polite"' in HTML
    assert '.favorite-quotes-progress' in HTML
