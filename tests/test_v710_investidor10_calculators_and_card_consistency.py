from pathlib import Path
import ast
import json
import re

from app.market_overview import parse_favorite_asset_metrics

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app/main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app/templates/index.html').read_text(encoding='utf-8')
VERSION = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()


def block_after(source, start, end):
    first = source.index(start)
    last = source.index(end, first + len(start))
    return source[first:last]


def test_investidor10_parser_reads_action_bdr_and_stock_indicators():
    html = '''<div>VARIAÇÃO (12M) -4,48%</div><div>P/L 8,60</div>
    <div>P/VP 2,13</div><div>DY 8,55%</div><div>LPA 4,23</div><div>VPA 20,65</div>'''
    for kind in ('acao', 'bdr', 'stocks', 'reit'):
        metrics = parse_favorite_asset_metrics(html, kind)
        assert metrics['variacao_12m'] == -4.48
        assert metrics['pl'] == 8.60
        assert metrics['pvp'] == 2.13
        assert metrics['dy'] == 8.55
        assert metrics['indicadores_fonte'] == 'Investidor10'


def test_investidor10_parser_reads_fii_daily_liquidity_and_yield():
    html = '''<main><h1>HGLG11</h1><div>HGLG11 DY (12M) 9,44%</div>
    <div>P/VP 0,87</div><div>Liquidez Diária R$ 16,37 M</div>
    <div>VARIAÇÃO (12M) -2,16%</div></main>'''
    metrics = parse_favorite_asset_metrics(html, 'fii')
    assert metrics['variacao_12m'] == -2.16
    assert metrics['pvp'] == 0.87
    assert metrics['dy'] == 9.44
    assert round(metrics['liquidez_diaria']) == 16_370_000
    assert 'pl' not in metrics


def test_investidor10_parser_reads_etf_capitalization_and_two_periods():
    html = '''<main><div>Capitalização R$ 16,73 B</div>
    <div>VARIAÇÃO (12M) 8,80%</div><div>VARIAÇÃO (60M) 69,63%</div>
    <div>DY 0,00%</div></main>'''
    metrics = parse_favorite_asset_metrics(html, 'etf')
    assert metrics['capitalizacao'] == 16_730_000_000
    assert metrics['variacao_12m'] == 8.80
    assert metrics['variacao_60m'] == 69.63
    assert metrics['dy'] == 0


def test_investidor10_metric_fetch_uses_each_asset_detail_page_and_persistent_cache():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_favorite_investidor10_metrics')
    calls = []

    class Response:
        status_code = 200
        text = '<div>VARIAÇÃO (12M) -4,48%</div><div>P/L 8,60</div><div>P/VP 2,13</div><div>DY 8,55%</div>'
        headers = {}

    def provider_get(provider, url, **kwargs):
        calls.append((provider, url, kwargs))
        return Response()

    namespace = {
        're': re,
        'USER_AGENT': 'Test Agent',
        '_provider_get': provider_get,
        'parse_favorite_asset_metrics': parse_favorite_asset_metrics,
        'safe_error_text': lambda exc, limit: str(exc)[:limit],
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(ROOT / 'app/main.py'), 'exec'), namespace)
    expected = {
        'acao': '/acoes/cpfe3/', 'fii': '/fiis/hglg11/', 'etf': '/etfs/bova11/',
        'internacional': '/etfs/ivvb11/', 'bdr': '/bdrs/aapl34/',
        'stocks': '/stocks/aapl/', 'reit': '/reits/o/',
    }
    for kind, path in expected.items():
        ticker = path.rstrip('/').split('/')[-1]
        result, stale, error = namespace['_favorite_investidor10_metrics'](kind, ticker)
        assert calls[-1][0] == 'investidor10'
        assert path in calls[-1][1]
        assert calls[-1][2]['cache_ttl'] == 900
        assert calls[-1][2]['stale_ttl'] == 30 * 86400
        assert not stale and not error
        assert result['variacao_12m'] == -4.48


def test_favorite_indicator_results_prioritize_investidor10_metrics():
    block = block_after(MAIN, 'def _favorite_asset_indicators(', 'def _favorite_required_metric_keys(')
    assert "investidor10_metrics, i10_stale, i10_error = _favorite_investidor10_metrics(tipo, ticker)" in block
    assert 'objects = [investidor10_metrics, statistics, financial, profile, indicators, quote]' in block
    assert "_favorite_number(investidor10_metrics.get('variacao_12m'))" in block
    assert "_favorite_number(investidor10_metrics.get('variacao_60m'))" in block
    assert "_favorite_number(investidor10_metrics.get('liquidez_diaria'))" in block


def test_favorites_calculator_contains_only_automatic_bazin_and_graham_methods():
    nav = block_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert 'data-page="rankings"' in nav
    assert 'data-page="indices"' not in nav and 'data-page="moedas"' not in nav and 'data-page="commodities"' not in nav
    market_tabs = block_after(HTML, '<div class="market-workspace-tabs"', '</div>')
    tokens = ['data-market-workspace-tab="rankings"', 'data-market-workspace-tab="commodities"',
              'data-market-workspace-tab="moedas"', 'data-market-workspace-tab="indices"']
    positions = [market_tabs.index(item) for item in tokens]
    assert positions == sorted(positions)
    assert 'id="favoritesShortcut"' in HTML and 'id="calculatorShortcut"' not in HTML
    assert 'id="page-calculadora"' not in HTML
    assert 'function openCalculatorInFavorites(' in HTML and 'openFavoriteAssetInCalculator' in HTML
    page = block_after(HTML, '<div id="favoritesCalculatorSection"', '<section id="page-seguranca"')
    assert 'Método Bazin' in page and 'Fórmula de Benjamin Graham' in page
    assert 'id="bazinAutoPanel"' in page and 'id="grahamAutoPanel"' in page
    assert 'Calculadoras automáticas' in page
    for retired in ('bazinDividends', 'bazinYield', 'bazinCurrentPrice', 'bazinResult', 'grahamLpa', 'grahamVpa', 'grahamCurrentPrice', 'grahamResult', 'valuation-formula', 'valuation-input-grid'):
        assert retired not in page
    assert 'scheduleCalculatorAssetSearch' in page
    assert "calculadora:'Calculadora'" not in HTML and "favoritos:'Favoritos'" in HTML


def test_automatic_bazin_uses_historical_annual_dividends_and_editable_six_percent_yield():
    page = block_after(HTML, '<div id="favoritesCalculatorSection"', '<section id="page-seguranca"')
    calculation = block_after(HTML, 'function updateCalculatorAutomaticResult(method){', 'function prefillUnsupportedCalculatorAsset(')
    assert 'id="bazinAutoYield"' in page and 'value="6" oninput="syncBazinAutoYield()"' in page
    assert "const minimumYield=valuationInputNumber('bazinAutoYield')" in calculation
    assert 'avg/(minimumYield/100)' in calculation
    assert 'average_annual_dividend' in calculation
    assert 'bazinDividends' not in page and 'bazinYield' not in page
    assert 'dy_minimo' in HTML
    assert 'Investidor10 é consultado primeiro' in page


def test_automatic_graham_uses_classical_number_formula_and_positive_source_fundamentals():
    page = block_after(HTML, '<div id="favoritesCalculatorSection"', '<section id="page-seguranca"')
    calculation = block_after(HTML, 'function updateCalculatorAutomaticResult(method){', 'function prefillUnsupportedCalculatorAsset(')
    assert 'Math.sqrt(22.5*lpa*vpa)' in calculation
    assert 'lpa>0&&vpa>0' in calculation
    assert 'id="grahamAutoLpa"' in page and 'id="grahamAutoVpa"' in page
    assert 'grahamLpa' not in page and 'grahamVpa' not in page
    assert 'Preço justo automático' in page
    assert 'Fórmula de Benjamin Graham' in page


def test_automatic_calculator_threshold_accepts_brazilian_decimal_comma():
    helper = block_after(HTML, 'function valuationInputNumber(', 'function syncBazinAutoYield(')
    assert "replace(',','.')" in helper
    assert 'id="bazinAutoYield"' in HTML
    assert 'type="text" inputmode="decimal"' in HTML


def test_market_icon_tiles_share_commodity_dimensions_and_project_theme_tooltip():
    styles = block_after(HTML, '<style id="v7-0-11-calculators-favorites-and-market-icon-standard">', '</style>')
    assert '.market-overview-icon-tile{' in styles
    assert 'width:42px!important' in styles and 'height:42px!important' in styles
    assert 'flex:0 0 42px!important' in styles
    assert 'market-overview-currency-tile>span' in styles
    assert 'body.light-theme .market-overview-icon-tile' in styles
    helper = block_after(HTML, 'function favoriteInvestidor10NameMarkup(', 'function favoritePriceMarkup(')
    assert 'favoriteAbbreviatedAssetName(name)' in helper
    assert 'data-hint="${escapeHTML(hint)}"' in helper
    assert 'showVariationMoneyTooltip(event,this)' in helper
    assert 'moveVariationMoneyTooltip(event,this)' in helper
    assert 'onfocus="showVariationMoneyTooltip(event,this)"' in helper


def test_all_saved_favorite_cards_share_fixed_dimensions_and_long_names_are_abbreviated():
    styles = block_after(HTML, '<style id="v7-0-11-calculators-favorites-and-market-icon-standard">', '</style>')
    assert '.favorites-asset-list>.favorite-asset-card:not(.favorite-result-card)' in styles
    assert 'height:88px!important' in styles
    assert 'min-height:88px!important' in styles
    assert 'max-height:88px!important' in styles
    assert 'favoriteAbbreviatedAssetName' in HTML
    assert "if(name.length>36)" in HTML
    assert 'Nome completo:' not in HTML
    assert 'const hint=name;' in HTML
    assert 'data-hint="${escapeHTML(hint)}"' in HTML
    assert 'overflow-wrap:anywhere!important' in styles


def test_release_metadata_for_v710_is_consistent():
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    status = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert VERSION == '7.0.31'
    assert 'version: "7.0.31"' in compose
    assert compose.count('v=7.0.31') == 2
    assert status['application_version'] == VERSION


def test_investidor10_metrics_are_requested_even_when_an_earlier_provider_raises():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_favorite_asset_indicators')
    calls = []

    def provider_failure(*args, **kwargs):
        raise NameError("indicators is not defined")

    def i10_metrics(kind, ticker):
        calls.append((kind, ticker))
        return ({'variacao_12m': -4.48, 'pl': 8.60, 'pvp': 2.13, 'dy': 8.55}, False, '')

    def finite(value):
        try:
            number = float(value)
            return number if number == number and abs(number) != float('inf') else None
        except (TypeError, ValueError):
            return None

    def pick(objects, aliases):
        for obj in objects:
            if not isinstance(obj, dict):
                continue
            for alias in aliases:
                if finite(obj.get(alias)) is not None:
                    return finite(obj[alias]), alias
        return None, ''

    namespace = {
        'datetime': __import__('datetime').datetime,
        'date': __import__('datetime').date,
        'timedelta': __import__('datetime').timedelta,
        'TZ': __import__('datetime').timezone.utc,
        '_variable_market_response': provider_failure,
        '_favorite_investidor10_metrics': i10_metrics,
        '_favorite_history_variation': lambda *args, **kwargs: None,
        '_favorite_number': finite,
        '_favorite_pick_number': pick,
        '_first_positive_price': lambda *values: next((finite(x) for x in values if finite(x) and finite(x) > 0), 0),
        '_favorite_dy_from_events': lambda *args: None,
        'finite_number': finite,
        'normalize_stock_payload': lambda payload: {},
        'normalize_stock_date': lambda value: None,
        'safe_error_text': lambda exc, limit: str(exc)[:limit],
        're': re,
        'VARIABLE_ASSET_TYPES': {'acao', 'fii', 'etf', 'internacional', 'bdr', 'stocks', 'reit', 'cripto'},
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(ROOT / 'app/main.py'), 'exec'), namespace)
    result = namespace['_favorite_asset_indicators']('bdr', 'AAPL34', {})
    assert calls == [('bdr', 'AAPL34')]
    assert result['variacao_12m'] == -4.48
    assert result['pl'] == 8.60
    assert result['pvp'] == 2.13
    assert result['dy'] == 8.55


def test_favorite_quote_worker_keeps_last_valid_snapshot_when_asset_worker_throws():
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, ast.FunctionDef)
                and item.name == '_favorite_asset_quote_worker')

    class Context:
        def __enter__(self): return self
        def __exit__(self, *args): return False

    class Logger:
        def exception(self, *args, **kwargs): pass

    class App:
        logger = Logger()
        def app_context(self): return Context()

    cached = {
        'cotacao': 44.38, 'moeda': 'BRL', 'fonte': 'Yahoo Finance',
        'atualizado_em': '2026-12-02T16:26:00-03:00',
        'indicadores': {'variacao_12m': -3.78, 'pl': 8.60, 'pvp': 2.13, 'dy': 8.55},
    }
    namespace = {
        'app': App(),
        '_favorite_asset_quote_snapshot': lambda *args, **kwargs: (_ for _ in ()).throw(NameError('indicators is not defined')),
        '_favorite_market_cache_get': lambda kind, ticker: dict(cached),
        'finite_number': lambda value: float(value) if value not in (None, '') else None,
        'safe_error_text': lambda exc, limit: str(exc)[:limit],
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(ROOT / 'app/main.py'), 'exec'), namespace)
    result = namespace['_favorite_asset_quote_worker']({'ticker': 'CPFE3', 'tipo': 'acao'})
    assert result['cotacao_disponivel'] is True
    assert result['cotacao'] == 44.38
    assert result['indicadores']['pl'] == 8.60
    assert result['indicadores']['dy'] == 8.55
    assert result['desatualizada'] is True
    assert result['cache_only'] is True
    assert 'indicators is not defined' in result['erro']


def test_progressive_favorite_quote_batch_does_not_reference_undefined_indicators_variable():
    block = block_after(HTML, 'function applyFavoriteQuoteBatch(items){', 'function setFavoriteQuoteProgress(')
    assert 'const mergedIndicators=' in block
    assert 'indicadores:mergedIndicators' in block
    assert 'const indicators' not in block
