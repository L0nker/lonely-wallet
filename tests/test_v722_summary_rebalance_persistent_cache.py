from pathlib import Path
import ast
import hashlib
import json
import math
import re
import sqlite3
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')
TREE = ast.parse(MAIN)


def _load(name, scope):
    node = next(node for node in TREE.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name)
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, str(ROOT / 'app' / 'main.py'), 'exec'), scope)
    return scope[name]


def _scope():
    path = tempfile.NamedTemporaryFile(suffix='.db', delete=False).name
    con = sqlite3.connect(path)
    con.execute('CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY,payload_json TEXT NOT NULL,updated_at REAL NOT NULL,source TEXT NOT NULL DEFAULT "")')
    con.commit()
    con.close()
    scope = {
        'json': json, 'hashlib': hashlib, 'math': math, 're': re, 'time': time,
        'unicodedata': unicodedata, 'sqlite3': sqlite3,
        'datetime': datetime, 'TZ': timezone.utc,
        'SUMMARY_REBALANCE_CACHE_KEY': 'summary-rebalance-insights:v1',
        '_api_cache_connection': lambda: sqlite3.connect(path, timeout=15),
        'app': SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None)),
    }
    scope['_snapshot_merge_valid'] = _load('_snapshot_merge_valid', scope)
    scope['_wallet_snapshot_get'] = _load('_wallet_snapshot_get', scope)
    scope['_wallet_snapshot_store'] = _load('_wallet_snapshot_store', scope)
    scope['_rebalance_category_key'] = _load('_rebalance_category_key', scope)
    scope['_summary_rebalance_signature'] = _load('_summary_rebalance_signature', scope)
    scope['_build_summary_rebalance_snapshot'] = _load('_build_summary_rebalance_snapshot', scope)
    return path, scope


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class _FakeWalletDB:
    def __init__(self, targets):
        self.targets = targets

    def execute(self, query, params=()):
        assert 'FROM distribuicao_alvo' in query
        return _Rows([{'nome': name, 'percentual': percent} for name, percent in self.targets])


def _sample_items():
    return [
        {'ticker': 'PETR4', 'tipo': 'acao', 'quantidade': 10, 'preco_medio': 10, 'investido': 100,
         'valor_atual': 10, 'cotacao_disponivel': True, 'avaliacao': {'score': 8}},
        {'ticker': 'VALE3', 'tipo': 'acao', 'quantidade': 10, 'preco_medio': 10, 'investido': 100,
         'valor_atual': 90, 'cotacao_disponivel': True, 'avaliacao': {'score': 4}},
        {'ticker': 'CDB1', 'tipo': 'renda_fixa', 'quantidade': 100, 'preco_medio': 1, 'investido': 100,
         'valor_atual': 100, 'cotacao_disponivel': True, 'avaliacao': {'score': None}},
    ]


def test_summary_rebalance_signature_ignores_quotes_and_fundamental_refresh_but_tracks_portfolio_inputs():
    _, scope = _scope()
    signature = scope['_summary_rebalance_signature']
    items = _sample_items()
    targets = {'acao': 20, 'renda_fixa': 60}
    original = signature(items, targets)
    refreshed = [dict(item, valor_atual=item['valor_atual'] * 1.7,
                      avaliacao={'score': 9 if item['ticker'] == 'PETR4' else 1}) for item in items]
    assert signature(refreshed, targets) == original
    changed_position = [dict(item) for item in items]
    changed_position[0]['quantidade'] += 1
    assert signature(changed_position, targets) != original
    assert signature(items, {'acao': 25, 'renda_fixa': 55}) != original


def test_rebalance_snapshot_distributes_target_by_score_and_persists_buy_decision_inputs():
    _, scope = _scope()
    snapshot = scope['_build_summary_rebalance_snapshot'](
        _sample_items(), {'acao': 20, 'renda_fixa': 60}, generated_at='2026-12-03T10:00:00+00:00'
    )
    decisions = snapshot['items']
    assert decisions['acao:PETR4']['ideal_pct'] == round(20 * 8 / 12, 6)
    assert decisions['acao:VALE3']['ideal_pct'] == round(20 * 4 / 12, 6)
    assert decisions['renda_fixa:CDB1']['ideal_pct'] == 60
    assert decisions['acao:PETR4']['buy'] is True
    assert decisions['acao:VALE3']['buy'] is False
    assert decisions['renda_fixa:CDB1']['buy'] is True


def test_f5_quote_and_rating_updates_reuse_persisted_rebalance_values_until_real_input_changes():
    path, scope = _scope()
    targets = [('Ações', 20), ('Renda Fixa', 60), ('FIIs', 20)]
    scope['db'] = lambda: _FakeWalletDB(targets)
    apply_cache = _load('_apply_summary_rebalance_cache', scope)

    first = apply_cache({'itens': _sample_items()})
    first_metrics = {
        item['ticker']: (item['summary_ideal_pct_cache'], item['summary_buy_decision_cache'])
        for item in first['itens']
    }
    assert first_metrics['PETR4'] == (round(20 * 8 / 12, 6), True)
    assert first_metrics['VALE3'] == (round(20 * 4 / 12, 6), False)
    first_timestamp = first['summary_rebalance_cache']['generated_at']
    first_signature = first['summary_rebalance_cache']['signature']
    assert first['summary_rebalance_cache']['persisted'] is False

    # Simulate /api/dashboard?full=1 refreshing quotes and fundamental scores.
    refreshed_items = [dict(item) for item in _sample_items()]
    refreshed_items[0].update(valor_atual=90, avaliacao={'score': 1})
    refreshed_items[1].update(valor_atual=10, avaliacao={'score': 9})
    second = apply_cache({'itens': refreshed_items})
    second_metrics = {
        item['ticker']: (item['summary_ideal_pct_cache'], item['summary_buy_decision_cache'])
        for item in second['itens']
    }
    assert second_metrics == first_metrics
    assert second['summary_rebalance_cache']['generated_at'] == first_timestamp
    assert second['summary_rebalance_cache']['persisted'] is True

    # A quantity change or a saved target change invalidates the snapshot.
    changed_items = [dict(item) for item in refreshed_items]
    changed_items[0]['quantidade'] += 1
    third = apply_cache({'itens': changed_items})
    assert third['summary_rebalance_cache']['signature'] != first_signature

    third_signature = third['summary_rebalance_cache']['signature']
    targets[:] = [('Ações', 30), ('Renda Fixa', 50), ('FIIs', 20)]
    fourth = apply_cache({'itens': changed_items})
    assert fourth['itens'][0]['summary_ideal_pct_cache'] != third['itens'][0]['summary_ideal_pct_cache']
    assert fourth['summary_rebalance_cache']['signature'] != third_signature

    con = sqlite3.connect(path)
    saved = con.execute('SELECT payload_json FROM wallet_snapshot_cache WHERE cache_key=?',
                         ('summary-rebalance-insights:v1',)).fetchone()
    con.close()
    assert saved and json.loads(saved[0])['signature'] == fourth['summary_rebalance_cache']['signature']
    Path(path).unlink(missing_ok=True)


def test_snapshot_merge_allows_explicit_null_for_rebalance_fields():
    _, scope = _scope()
    merge = scope['_snapshot_merge_valid']
    merged = merge(
        {'summary_ideal_pct_cache': 12.5, 'summary_buy_decision_cache': True},
        {'summary_ideal_pct_cache': None, 'summary_buy_decision_cache': None}
    )
    assert merged['summary_ideal_pct_cache'] is None
    assert merged['summary_buy_decision_cache'] is None


def test_frontend_uses_persistent_rebalance_fields_for_render_sort_and_reload():
    ideal = HTML[HTML.index('function idealPercentForAsset('):HTML.index('\nfunction syncDashboardCategoryFilters', HTML.index('function idealPercentForAsset('))]
    assert 'summary_ideal_pct_cache' in ideal
    assert 'summary_buy_decision_cache' in ideal
    assert 'O snapshot SQLite é a fonte autoritativa' in ideal
    assert 'function buyDecisionForAsset(item,totalPortfolio=0)' in ideal
    sorting = HTML[HTML.index('function positionSortValue('):HTML.index('\nfunction sortPositionAssets', HTML.index('function positionSortValue('))]
    assert 'buyDecisionForAsset(item,totalPortfolio)' in sorting
    renderer = HTML[HTML.index("['idealPct','% Ideal'"):HTML.index("\n", HTML.index("['comprar','Comprar?'", HTML.index("['idealPct','% Ideal'")))]
    assert 'buyDecisionForAsset(i,totalPortfolio)' in renderer
    assert 'summary_ideal_pct_cache' in renderer


def test_dashboard_hydrates_rebalance_cache_before_cached_render_and_after_full_refresh():
    start = MAIN.index("@app.route('/api/dashboard')")
    end = MAIN.index('\n\n# Consulta de renda variável', start)
    route = MAIN[start:end]
    assert "cached_payload = _apply_summary_rebalance_cache(cached_payload)" in route
    assert 'portfolio = _apply_summary_rebalance_cache(portfolio)' in route
    assert "_wallet_snapshot_store('dashboard', cached_payload" in route


def test_rebalance_cache_normalizes_distribution_and_position_aliases():
    _, scope = _scope()
    normalize = scope['_rebalance_category_key']
    assert normalize('ETFs Internacionais') == 'internacional'
    assert normalize('ETFs') == 'etf'
    assert normalize('Tesouro Direto') == 'tesouro'
    snapshot = scope['_build_summary_rebalance_snapshot'](
        [{'ticker': 'TD11', 'tipo': 'tesouro_direto', 'quantidade': 1, 'preco_medio': 100,
          'investido': 100, 'valor_atual': 100, 'cotacao_disponivel': True,
          'avaliacao': {'score': None}}],
        {'tesouro': 25}
    )
    assert snapshot['items']['tesouro:TD11']['ideal_pct'] == 25


def test_rebalance_cache_rolls_over_once_per_local_calendar_day():
    _, scope = _scope()

    class _FakeDateTime:
        day = '2026-12-03'

        @classmethod
        def now(cls, _tz):
            return SimpleNamespace(date=lambda: SimpleNamespace(isoformat=lambda: cls.day))

    scope['datetime'] = _FakeDateTime
    signature = scope['_summary_rebalance_signature']
    items = _sample_items()
    targets = {'acao': 20, 'renda_fixa': 60}
    today_signature = signature(items, targets)
    assert signature(items, targets) == today_signature
    _FakeDateTime.day = '2026-12-04'
    assert signature(items, targets) != today_signature


def test_dashboard_rebalance_payload_includes_distribution_targets_for_immediate_summary_render():
    path, scope = _scope()
    targets = [('Renda Fixa', 40), ('Ações', 20), ('FIIs', 20), ('ETFs', 10), ('ETFs Internacionais', 10)]
    scope['db'] = lambda: _FakeWalletDB(targets)
    apply_cache = _load('_apply_summary_rebalance_cache', scope)

    payload = apply_cache({'itens': _sample_items()})

    assert payload['summary_distribution_targets'] == [
        {'nome': name, 'percentual': percent} for name, percent in targets
    ]
    assert payload['summary_distribution_targets'][0]['percentual'] == 40
    assert payload['summary_distribution_targets'][4]['percentual'] == 10
    Path(path).unlink(missing_ok=True)


def test_dashboard_distribution_targets_are_hydrated_before_summary_render_and_cached_on_navigation():
    helper_start = HTML.index('function hydrateDashboardDistributionTargets(payload){')
    helper_end = HTML.index('\nfunction idealPercentForAsset', helper_start)
    helper = HTML[helper_start:helper_end]
    assert 'payload.summary_distribution_targets' in helper
    assert 'distributionItems=payload.summary_distribution_targets' in helper

    refresh_start = HTML.index('async function refresh(){')
    refresh_end = HTML.index('\n\n\nfunction categoryKeyFromName', refresh_start)
    refresh = HTML[refresh_start:refresh_end]
    assert refresh.index('hydrateDashboardDistributionTargets(state)') < refresh.index('render();')

    navigation_start = HTML.index("function showPage(name,historyMode='push',requestedMarketTab=null){")
    navigation_end = HTML.index("document.getElementById('nav').addEventListener('click'", navigation_start)
    navigation = HTML[navigation_start:navigation_end]
    assert "if(name==='resumo'&&previousPage&&previousPage!==targetPage)refresh();" in navigation

    load_start = HTML.index('async function loadDistribution(){')
    load_end = HTML.index('\nfunction distributionSum()', load_start)
    load = HTML[load_start:load_end]
    assert 'state?.summary_distribution_targets' in load
    assert "await api('/api/distribuicao')" in load  # legacy snapshot fallback only
    assert 'state.summary_distribution_targets=distributionItems.map' in load


def test_summary_category_header_reads_the_configured_distribution_percentage():
    marker = 'const target=distributionItems.find(x=>categoryKeyFromName(x.nome)===cat.key)'
    start = HTML.index(marker)
    end = HTML.index('const categoryMetrics=', start)
    block = HTML[start:end]
    assert 'hasTarget=Boolean(target&&Number.isFinite(Number(target.percentual)))' in block
    metrics = HTML[end:HTML.index('const moveControls=', end)]
    assert "hasTarget?Math.round(ideal)+'%'" in metrics
