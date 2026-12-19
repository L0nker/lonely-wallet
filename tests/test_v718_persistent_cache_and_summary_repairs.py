from pathlib import Path
import ast
import json
import math
import sqlite3
import time
import tempfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')
TREE = ast.parse(MAIN)


def _function(name):
    node = next(node for node in TREE.body if isinstance(node, ast.FunctionDef) and node.name == name)
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    return module


def _load(name, **namespace):
    scope = {'json': json, 'math': math, 'sqlite3': sqlite3, 'time': time}
    scope.update(namespace)
    exec(compile(_function(name), str(ROOT / 'app' / 'main.py'), 'exec'), scope)
    return scope[name]


def test_persistent_wallet_cache_keeps_last_valid_quote_and_recomputes_totals():
    temp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    temp.close()
    database_path = temp.name
    connection = sqlite3.connect(database_path)
    connection.execute('CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY,payload_json TEXT NOT NULL,updated_at REAL NOT NULL,source TEXT NOT NULL DEFAULT "")')
    connection.close()
    app = SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None))
    connect = lambda: sqlite3.connect(database_path)
    store = _load('_wallet_snapshot_store', _api_cache_connection=connect, app=app, _snapshot_merge_valid=_load('_snapshot_merge_valid'), _reconcile_market_position_values=_load('_reconcile_market_position_values'))
    get = _load('_wallet_snapshot_get', _api_cache_connection=connect)

    first = {
        'itens': [{
            'ticker': 'PETR4', 'investido': 100, 'valor_atual': 125, 'preco_atual': 25,
            'lucro': 25, 'lucro_pct': 25, 'cotacao_disponivel': True,
            'cotacao_referencia_disponivel': True, 'cotacao_ultima_atualizacao': '2026-12-02T20:00:00-03:00'
        }],
        'resumo': {'investido': 100, 'atual': 125, 'lucro': 25, 'ativos': 1},
        'operacoes': [], 'alocacao': {'acao': 125}
    }
    assert store('dashboard', first, 'snapshot inicial') is True

    failed_refresh = {
        'itens': [{
            'ticker': 'PETR4', 'investido': 100, 'valor_atual': 100, 'preco_atual': None,
            'lucro': None, 'lucro_pct': None, 'cotacao_disponivel': False,
            'cotacao_referencia_disponivel': False
        }],
        'resumo': {'investido': 100, 'atual': 100, 'lucro': 0, 'ativos': 1},
        'operacoes': [], 'alocacao': {'acao': 100}
    }
    assert store('dashboard', failed_refresh, 'consulta sem cotação') is True
    snapshot = get('dashboard')['payload']
    item = snapshot['itens'][0]
    assert item['preco_atual'] == 25
    assert item['valor_atual'] == 125
    assert item['cotacao_desatualizada'] is True
    assert snapshot['resumo']['atual'] == 125
    assert snapshot['resumo']['lucro'] == 25
    Path(database_path).unlink(missing_ok=True)


def test_dashboard_snapshot_persists_domain_sidecars_for_variable_data():
    start = MAIN.index('def _write_dashboard_snapshot(')
    end = MAIN.index('\n\nPROVENTOS_SYNC_CACHE', start)
    writer = MAIN[start:end]
    for key in ('positions', 'calculated-totals', 'proventos-dashboard', 'operations-history', 'historical-data'):
        assert repr(key) in writer
    assert "_wallet_snapshot_store('dashboard', payload, source='Dashboard')" in writer
    assert '_wallet_snapshot_store(key, value, source=' in writer


def test_currency_symbols_have_equal_centered_tiles_and_responsive_long_symbols():
    block = HTML[HTML.index('<style id="v7-0-18-currency-and-cache-layout">'):HTML.index('</style>', HTML.index('<style id="v7-0-18-currency-and-cache-layout">'))]
    assert 'display:flex!important' in block
    assert 'align-items:center!important' in block
    assert 'justify-content:center!important' in block
    assert 'width:42px!important;height:42px!important' in block
    assert 'flex:0 0 42px!important' in block
    assert 'data-symbol-length="3"' in block and 'data-symbol-length="4"' in block and 'data-symbol-length="5"' in block


def test_favorite_tooltip_keeps_only_source_and_timestamp():
    start = HTML.index('function favoritePriceMarkup(')
    end = HTML.index('function favoriteMetricValue(', start)
    markup = HTML[start:end]
    assert 'Fonte:' in markup and 'Data e hora:' in markup
    assert 'Tipo de cotação:' not in markup


def test_summary_groups_list_wallet_positions_without_distribution_dependency():
    start = HTML.index('function renderPositionGroups(')
    end = HTML.index('\n// Os controles ficam em uma coluna própria', start)
    groups = HTML[start:end]
    assert 'actualRows=Array.isArray(rows)?rows:[]' in groups
    assert 'actualRows.filter(item=>positionCategoryKey(item)===cat.key)' in groups
    assert 'const configuredCategoryKeys=summaryMode' in groups
    assert 'configuredCategoryKeys.has(cat.key)' in groups
    assert 'actualRows.some(item=>positionCategoryKey(item)===cat.key) || configuredCategoryKeys.has(cat.key)' in groups
    assert 'const categoryRows=actualRows.filter(item=>positionCategoryKey(item)===cat.key)' in groups
    assert 'meta não configurada' in groups
    assert 'summaryExpandedAssetGroups[cat.key]!==false' in groups
    assert "'outros'" in HTML[HTML.index('function positionCategoryKey('):HTML.index('function isVariableAssetForInsights(')]


def test_profit_and_highlight_insights_consider_all_classes_but_only_verified_returns():
    start = HTML.index('function renderPositionInsights(rows){')
    end = HTML.index('\nfunction toggleAssetGroup(', start)
    insights = HTML[start:end]
    assert 'const allRows=Array.isArray(rows)?rows:[]' in insights
    assert 'const eligibleRows=allRows.filter(isVariableAssetForInsights)' in insights
    assert 'const countableRows=eligibleRows.filter' in insights
    assert 'const sorted=eligibleRows.filter' in insights
    assert '${winners} de ${eligibleRows.length}' in insights
    assert 'excluindo Renda Fixa.' in insights
    assert 'sem variação ·' not in insights
    assert "const distributionConfigured=(distributionItems||[]).some" in insights
    assert 'valuation confiáveis' in insights


def test_profit_positions_include_any_class_when_verified_financial_inputs_exist():
    start = HTML.index('function isVariableQuotedPosition(item){')
    end = HTML.index('\nfunction getProfitPositionRows()', start)
    helper = HTML[start:end]
    assert 'Number(item.investido)>0' in helper
    assert 'Number(item.valor_atual)>0' in helper
    assert 'profitPositionReturnPct(item)!==null' in helper
    assert 'isVariableAssetForInsights' not in helper


def test_dashboard_reload_uses_cache_before_showing_boot_overlay():
    boot = HTML[HTML.index('async function detectDashboardBoot()'):HTML.index('function dashboardRetryDelay(')]
    refresh = HTML[HTML.index('async function refresh(){'):HTML.index('\n\n\nfunction categoryKeyFromName')]
    assert 'dashboardBootLoaderVisible=true' in boot
    assert 'setDashboardDataWait(' not in boot
    assert 'dashboardCacheWaitTimer=setTimeout' in refresh
    assert '},700)' in refresh
    assert "refreshDashboardInBackground(" not in refresh
    assert "render();" in refresh
    assert "finishInitialDashboardLoading();" in refresh
    quote_worker = MAIN[
        MAIN.index("def _quote_worker_process_active_wallet():"):
        MAIN.index("def _quote_worker_tick()", MAIN.index("def _quote_worker_process_active_wallet():"))
    ]
    assert "_quote_worker_download_yahoo_batch(yahoo_assets)" in quote_worker
    assert "b3_session_window" not in quote_worker
    assert "us_market_session_window" not in quote_worker
    assert "_quote_worker_window_due" in quote_worker
    assert '<body>' in HTML and '<body class="dashboard-wait-lock">' not in HTML


def test_currency_tile_has_commodity_box_and_centered_long_symbols():
    block = HTML[HTML.index('<style id="v7-0-18-currency-tile-visual-fix">'):HTML.index('</style>', HTML.index('<style id="v7-0-18-currency-tile-visual-fix">'))]
    assert 'width:42px!important;height:42px!important' in block
    assert 'display:flex!important;align-items:center!important;justify-content:center!important' in block
    assert 'border-radius:10px!important;background:rgba(255,255,255,.14)!important' in block
    assert 'data-symbol-length="3"' in block and 'data-symbol-length="4"' in block and 'data-symbol-length="5"' in block
    assert 'body.light-theme' in block


def test_summary_gain_and_allocation_totals_ignore_unverified_cost_fallbacks():
    helper_start = HTML.index('function sumAssetCapitalGainBreakdown(')
    helper_end = HTML.index('\nfunction sumAssetCapitalGain(', helper_start)
    helper = HTML[helper_start:helper_end]
    assert 'if(!isPositionValuationVerified(item))return totals;' in helper
    assert 'const variation=current-invested;' in helper
    assert 'totals.gain+=variation' in helper
    assert 'totals.loss+=variation' in helper
    groups = HTML[HTML.index('function renderPositionGroups('):HTML.index('\n// Os controles ficam em uma coluna própria', HTML.index('function renderPositionGroups('))]
    assert 'verifiedPositionCurrentValue(item)||0' in groups
    assert "Dados incompletos" in groups


def test_opportunities_do_not_require_distribution_goal_for_unconfigured_classes():
    start = HTML.index('function getOpportunityRows(){')
    end = HTML.index('\nlet opportunityPage=', start)
    helper = HTML[start:end]
    assert 'const allocationNotConfigured=idealPct===null' in helper
    assert '.filter(item=>item.allocationNotConfigured||item.portfolioPct<item.idealPct-0.005)' in helper
    assert 'preco_atual)>0' in helper and 'preco_medio)>0' in helper



def test_persistent_dashboard_cache_reconciles_saldo_to_displayed_quote():
    temp = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
    temp.close()
    database_path = temp.name
    connection = sqlite3.connect(database_path)
    connection.execute('CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY,payload_json TEXT NOT NULL,updated_at REAL NOT NULL,source TEXT NOT NULL DEFAULT "")')
    connection.close()
    app = SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None))
    connect = lambda: sqlite3.connect(database_path)
    normalize = _load('_reconcile_market_position_values')
    store = _load(
        '_wallet_snapshot_store',
        _api_cache_connection=connect,
        app=app,
        _snapshot_merge_valid=_load('_snapshot_merge_valid'),
        _reconcile_market_position_values=normalize,
    )

    payload = {
        'itens': [{
            'ticker': 'SANB4', 'tipo': 'acao', 'quantidade': 91,
            'preco_medio': 14.04, 'preco_atual': 13.01,
            'investido': 1277.64, 'valor_atual': 1201.20,
            'cotacao_referencia_disponivel': True,
            'cotacao_disponivel': False, 'cotacao_desatualizada': True,
            'proventos': 7.06,
        }],
        'resumo': {'investido': 1277.64, 'atual': 1201.20, 'lucro': -76.44, 'ativos': 1},
        'operacoes': [],
        'alocacao': {'acao': 1201.20},
    }
    assert store('dashboard', payload, 'snapshot SANB4') is True
    snapshot = _load('_wallet_snapshot_get', _api_cache_connection=connect)('dashboard')['payload']
    item = snapshot['itens'][0]
    assert item['valor_atual'] == 1183.91
    assert item['investido'] == 1277.64
    assert snapshot['resumo']['atual'] == 1183.91
    assert snapshot['resumo']['investido'] == 1277.64
    assert snapshot['resumo']['lucro'] == -93.73
    assert snapshot['alocacao']['acao'] == 1183.91
    Path(database_path).unlink(missing_ok=True)


def test_market_balance_reconciliation_preserves_unquoted_and_fixed_income_values():
    normalize = _load('_reconcile_market_position_values')
    result = normalize({
        'itens': [
            {
                'ticker': 'SANB4', 'tipo': 'acao', 'quantidade': 91,
                'preco_atual': 13.01, 'valor_atual': 1201.20,
                'cotacao_referencia_disponivel': True,
            },
            {
                'ticker': 'ABCD3', 'tipo': 'acao', 'quantidade': 10,
                'preco_atual': None, 'valor_atual': 500.0,
                'cotacao_referencia_disponivel': False,
            },
            {
                'ticker': 'CDB123', 'tipo': 'renda_fixa', 'quantidade': 1,
                'preco_atual': None, 'valor_atual': 1300.0,
                'cotacao_referencia_disponivel': False,
            },
        ],
        'resumo': {'investido': 0, 'atual': 3001.20, 'lucro': 3001.20, 'ativos': 3},
        'alocacao': {'acao': 1701.20, 'renda_fixa': 1300.0},
    })
    assert result['itens'][0]['valor_atual'] == 1183.91
    assert result['itens'][1]['valor_atual'] == 500.0
    assert result['itens'][2]['valor_atual'] == 1300.0
    assert result['resumo']['atual'] == 2983.91
    assert result['alocacao']['acao'] == 1683.91
    assert result['alocacao']['renda_fixa'] == 1300.0
