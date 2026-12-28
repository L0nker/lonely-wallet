from pathlib import Path
import ast
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace

from app.market_overview import parse_favorite_asset_metrics

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


def _function(name):
    tree = ast.parse(MAIN)
    node = next(item for item in tree.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name)
    node.decorator_list = []
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    return module


def _load(name, **scope):
    values = {'time': time, 'datetime': datetime, 'TZ': timezone.utc, 'finite_number': lambda value: float(value) if value not in (None, '') else None}
    values.update(scope)
    exec(compile(_function(name), str(ROOT / 'app' / 'main.py'), 'exec'), values)
    return values[name]


def test_opportunities_modal_places_pvp_before_average_and_links_asset_names_without_tooltips():
    modal = HTML[HTML.index('id="opportunityBack"'):HTML.index('id="profitPositionsBack"')]
    header = modal[modal.index('<thead>'):modal.index('</thead>')]
    assert header.index('<th>P/VP</th>') < header.index('<th>Preço Médio</th>')
    render = HTML[HTML.index('function opportunityAssetNameMarkup('):HTML.index('\nfunction renderOpportunityModal()', HTML.index('function opportunityAssetNameMarkup('))]
    assert 'investidor10AssetUrl(ticker,item?.tipo)' in render
    assert 'target="_blank"' in render
    assert 'rel="noopener noreferrer"' in render
    assert 'data-hint' not in render and 'title=' not in render
    assert 'class="opportunity-asset-link"' in render
    css = HTML[HTML.index('<style id="v7-0-29-opportunity-pvp-column">'):HTML.index('</style>', HTML.index('<style id="v7-0-29-opportunity-pvp-column">'))]
    assert 'text-decoration:none!important' in css


def test_opportunities_modal_uses_equal_column_widths_and_consistent_alignment():
    css_start = HTML.index('<style id="v7-0-29-opportunity-pvp-column">')
    css_end = HTML.index('</style>', css_start)
    css = HTML[css_start:css_end]
    assert '.opportunity-modal .opportunity-table th,' in css
    assert '.opportunity-modal .opportunity-table td{width:16.666667%!important;text-align:center!important;' in css
    assert '.opportunity-modal .opportunity-table th:first-child,' in css
    assert '.opportunity-modal .opportunity-table td:first-child{text-align:left!important}' in css
    assert 'table-layout:fixed!important' in css


def test_opportunities_pvp_loads_persistent_cache_before_refreshing_and_renders_it():
    render = HTML[HTML.index('function opportunityPvpMarkup('):HTML.index('\nfunction renderOpportunityModal()', HTML.index('function opportunityPvpMarkup('))]
    loader = HTML[HTML.index('async function loadOpportunityPvpForCurrentPage()'):HTML.index('\nfunction changeOpportunityPage', HTML.index('async function loadOpportunityPvpForCurrentPage()'))]
    assert 'opportunityPvpCache[opportunityPvpKey(item)]' in render
    assert "'/api/oportunidades/pvp?cache_only=1&'" in loader
    assert "'/api/oportunidades/pvp?refresh=1&'" in loader
    assert 'mergeOpportunityPvpCache(cached)' in loader
    assert 'mergeOpportunityPvpCache(refreshed)' in loader
    assert "<td class=\"opportunity-pvp\">${opportunityPvpMarkup(item)}</td>" in HTML


def test_opportunities_pvp_persistent_cache_keeps_last_valid_value_when_source_has_no_value():
    saved = {}
    now = [1_800_000_000.0]

    def wallet_get(key):
        value = saved.get(key)
        return {'payload': dict(value), 'updated_at': now[0], 'source': 'test'} if value else None

    def wallet_store(key, payload, source=''):
        previous = saved.get(key, {})
        merged = dict(previous)
        merged.update({k: v for k, v in payload.items() if v not in (None, '', [], {})})
        saved[key] = merged
        return True

    cache_key = _load('_opportunity_pvp_cache_key')
    cache_get = _load('_opportunity_pvp_cache_get', _wallet_snapshot_get=wallet_get,
                      _opportunity_pvp_cache_key=cache_key,
                      time=SimpleNamespace(time=lambda: now[0]), finite_number=lambda value: float(value) if value is not None else None,
                      OPPORTUNITY_PVP_CACHE_TTL=12 * 3600)
    cache_store = _load('_opportunity_pvp_cache_store', _wallet_snapshot_store=wallet_store,
                        _opportunity_pvp_cache_get=cache_get, _opportunity_pvp_cache_key=cache_key, time=SimpleNamespace(time=lambda: now[0]),
                        datetime=datetime, TZ=timezone.utc)
    assert cache_store('fii', 'HGLG11', 0.87, False) is True
    assert cache_get('fii', 'HGLG11')['pvp'] == 0.87
    assert cache_store('fii', 'HGLG11', None, False) is False
    assert cache_get('fii', 'HGLG11')['pvp'] == 0.87


def test_opportunities_pvp_api_returns_persistent_values_without_refresh_when_cache_is_requested():
    calls = []
    cache = {'fii:HGLG11': {'pvp': 0.87, 'atualizado_em': '2026-12-03T12:00:00-03:00',
                            'fonte': 'Investidor10', 'desatualizado': False}}

    class Args:
        def getlist(self, key):
            return ['fii:HGLG11'] if key == 'asset' else []
        def get(self, key):
            return '1' if key == 'cache_only' else None

    def lookup(kind, ticker):
        return cache.get(f'{kind}:{ticker}')

    endpoint = _load('opportunity_pvp_api', request=SimpleNamespace(args=Args()),
                     _variable_asset_symbol=lambda kind, ticker: (ticker, ''),
                     OPPORTUNITY_PVP_INVESTIDOR10_TYPES={'fii'},
                     _opportunity_pvp_cache_get=lookup,
                     _favorite_investidor10_metrics=lambda *args: calls.append(args) or ({'pvp': 1.0}, False, ''),
                     jsonify=lambda **kwargs: kwargs,
                     app=SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None)),
                     safe_error_text=lambda exc, limit: str(exc)[:limit])
    result = endpoint()
    assert result['ok'] is True
    assert result['itens']['fii:HGLG11']['pvp'] == 0.87
    assert calls == []


def test_opportunities_pvp_api_refreshes_from_investidor10_and_persists_valid_metric():
    cached = {}
    persisted = []

    class Args:
        def getlist(self, key):
            return ['acao:PETR4'] if key == 'asset' else []
        def get(self, key):
            return '1' if key == 'refresh' else None

    def cache_get(kind, ticker):
        return cached.get(f'{kind}:{ticker}')

    def cache_store(kind, ticker, pvp, source_stale=False):
        cached[f'{kind}:{ticker}'] = {'pvp': pvp, 'atualizado_em': '2026-12-04T00:00:00-03:00',
                                      'fonte': 'Investidor10', 'desatualizado': source_stale}
        persisted.append((kind, ticker, pvp, source_stale))
        return True

    endpoint = _load('opportunity_pvp_api', request=SimpleNamespace(args=Args()),
                     _variable_asset_symbol=lambda kind, ticker: (ticker, ''),
                     OPPORTUNITY_PVP_INVESTIDOR10_TYPES={'acao'},
                     _opportunity_pvp_cache_get=cache_get,
                     _opportunity_pvp_cache_store=cache_store,
                     _favorite_investidor10_metrics=lambda kind, ticker: ({'pvp': 1.05}, False, ''),
                     jsonify=lambda **kwargs: kwargs,
                     app=SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None)),
                     safe_error_text=lambda exc, limit: str(exc)[:limit])
    result = endpoint()
    assert persisted == [('acao', 'PETR4', 1.05, False)]
    assert result['itens']['acao:PETR4']['pvp'] == 1.05


def test_investidor10_parser_pvp_is_read_from_public_action_and_fii_detail_pages():
    action = parse_favorite_asset_metrics('<main><h1>PETR4</h1><div>P/VP 1,05</div></main>', 'acao')
    fii = parse_favorite_asset_metrics('<main><h1>HGLG11</h1><div>P/VP 0,87</div></main>', 'fii')
    assert action['pvp'] == 1.05
    assert fii['pvp'] == 0.87


def test_opportunities_pvp_is_persisted_per_asset_in_active_wallet_sqlite_snapshot_cache():
    helper = MAIN[MAIN.index('def _opportunity_pvp_cache_key('):MAIN.index('\n\n@app.route(\'/api/oportunidades/pvp\')', MAIN.index('def _opportunity_pvp_cache_key('))]
    assert "return f\"opportunity-pvp:{str(tipo or '').strip().lower()}:{str(ticker or '').strip().upper()}\"" in helper
    assert '_wallet_snapshot_get(' in helper
    assert '_wallet_snapshot_store(' in helper
    assert "source='Investidor10 · P/VP de Oportunidades de compra'" in helper
    assert 'OPPORTUNITY_PVP_CACHE_TTL = 12 * 60 * 60' in MAIN


def test_opportunities_pvp_cache_survives_process_restart_in_wallet_sqlite():
    import sqlite3
    import tempfile
    from types import SimpleNamespace

    handle = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    database_path = handle.name
    handle.close()
    connection = sqlite3.connect(database_path)
    connection.execute('CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY,payload_json TEXT NOT NULL,updated_at REAL NOT NULL,source TEXT NOT NULL DEFAULT "")')
    connection.close()

    def connect():
        return sqlite3.connect(database_path)

    merge = _load('_snapshot_merge_valid')
    wallet_store = _load('_wallet_snapshot_store', sqlite3=sqlite3, json=json, time=time,
                         _api_cache_connection=connect, _snapshot_merge_valid=merge,
                         app=SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None)))
    wallet_get = _load('_wallet_snapshot_get', sqlite3=sqlite3, json=json,
                       _api_cache_connection=connect)
    key = _load('_opportunity_pvp_cache_key')
    pvp_store = _load('_opportunity_pvp_cache_store', finite_number=lambda value: float(value) if value is not None else None,
                      time=time, datetime=datetime, TZ=timezone.utc, _opportunity_pvp_cache_get=lambda kind, ticker: None,
                      _opportunity_pvp_cache_key=key, _wallet_snapshot_store=wallet_store,
                      OPPORTUNITY_PVP_CACHE_TTL=12 * 3600)
    assert pvp_store('fii', 'HGLG11', 0.87, False) is True

    # Re-open through a separate helper scope, as a fresh process would.
    pvp_get = _load('_opportunity_pvp_cache_get', _wallet_snapshot_get=wallet_get,
                    _opportunity_pvp_cache_key=key, time=time,
                    finite_number=lambda value: float(value) if value is not None else None,
                    OPPORTUNITY_PVP_CACHE_TTL=12 * 3600)
    assert pvp_get('fii', 'HGLG11')['pvp'] == 0.87
    Path(database_path).unlink(missing_ok=True)
