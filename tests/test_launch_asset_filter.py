"""Regression coverage for launch ticker filtering and subscription-right classification."""
import ast
import re
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

MAIN = Path("app/main.py").read_text(encoding="utf-8")
HTML = Path("app/templates/index.html").read_text(encoding="utf-8")


class _FakeBrapiResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def _load_subscription_helpers(connection):
    tree = ast.parse(MAIN)
    names = {
        "_pluggy_asset_type",
        "_pluggy_ticker",
        "_subscription_underlying_ticker",
        "_refine_pluggy_asset_type",
        "_subscription_underlying_asset_type",
        "_normalize_subscription_operation_asset_types",
    }
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    calls = []

    def brapi_get(_url, params=None, **_kwargs):
        symbol = (params or {}).get("search")
        calls.append(symbol)
        if symbol == "MXRF11":
            return _FakeBrapiResponse({
                "stocks": [{"stock": "MXRF11", "subType": "FII", "type": "fund"}]
            })
        return _FakeBrapiResponse({"stocks": []})

    namespace = {
        "re": re,
        "time": time,
        "requests": SimpleNamespace(RequestException=Exception),
        "db": lambda: connection,
        "active_scope_key": lambda: "test-wallet",
        "_ASSET_CLASS_CACHE": {},
        "_ASSET_CLASS_CACHE_TTL": 86400,
        "_brapi_token": lambda: "",
        "_brapi_get": brapi_get,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    namespace["brapi_calls"] = calls
    return namespace


def _connection():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE integracao_estado(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
        CREATE TABLE pluggy_position_snapshots(
            item_id TEXT, investment_id TEXT, ticker TEXT, asset_type TEXT,
            quantity REAL, amount_original REAL, balance REAL, snapshot_at TEXT,
            baseline_at TEXT DEFAULT ''
        );
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY, ticker TEXT, tipo TEXT, lado TEXT,
            quantidade REAL, preco REAL, data TEXT, custos REAL, status TEXT,
            data_registro TEXT, data_execucao TEXT, detalhes TEXT
        );
    """)
    return con


def test_b3_subscription_right_uses_underlying_ticker_class():
    con = _connection()
    helpers = _load_subscription_helpers(con)
    assert helpers["_subscription_underlying_ticker"]("MXRF12") == "MXRF11"
    assert helpers["_subscription_underlying_ticker"]("MXRF13") == "MXRF11"
    assert helpers["_subscription_underlying_ticker"]("PETR4") is None

    resolved = helpers["_refine_pluggy_asset_type"]({
        "type": "EQUITY", "subtype": "STOCK", "code": "MXRF12", "name": "MXRF12"
    })
    assert resolved == "fii"
    assert helpers["brapi_calls"][0] == "MXRF11"
    assert con.execute(
        "SELECT valor FROM integracao_estado WHERE chave='pluggy_asset_class:MXRF12'"
    ).fetchone()[0] == "fii"


def test_existing_launch_rows_are_reclassified_by_underlying_asset():
    con = _connection()
    con.execute(
        "INSERT INTO operacoes VALUES(1,'MXRF12','acao','compra',10,0.15,'2026-07-01',0,'executada','','','{}')"
    )
    con.execute(
        "INSERT INTO pluggy_position_snapshots VALUES('item-1','inv-1','MXRF12','acao',10,1.5,1.6,'2026-07-01','')"
    )
    con.commit()
    helpers = _load_subscription_helpers(con)
    rows = [{"id": 1, "ticker": "MXRF12", "tipo": "acao"}]

    changed = helpers["_normalize_subscription_operation_asset_types"](rows)

    assert changed == 1
    assert rows[0]["tipo"] == "fii"
    assert con.execute("SELECT tipo FROM operacoes WHERE id=1").fetchone()[0] == "fii"
    assert con.execute(
        "SELECT asset_type FROM pluggy_position_snapshots WHERE ticker='MXRF12'"
    ).fetchone()[0] == "fii"
    assert con.execute(
        "SELECT valor FROM integracao_estado WHERE chave='pluggy_asset_class:MXRF12'"
    ).fetchone()[0] == "fii"


def test_each_asset_class_has_its_own_ticker_search_field():
    assert 'id="operationAssetFilter"' not in HTML
    assert 'class="operation-asset-filter field"' not in HTML
    assert "let operationGroupAssetFilters={};" in HTML
    renderer_start = HTML.index("function renderOperationsByType(allOps){")
    renderer_end = HTML.index("function renderImportedBalances(", renderer_start)
    renderer = HTML[renderer_start:renderer_end]
    assert "operationGroupsData.forEach(op=>" in renderer
    assert "operationsForGroup(key)" in renderer
    assert 'class="operation-group-filter-input" type="search"' in renderer
    assert 'oninput="setOperationGroupAssetFilter(this)"' in renderer
    assert "placeholder=" in renderer
    assert "Buscar ticker em " in renderer
    assert "operationAssetFilter" not in renderer


def test_ticker_search_is_isolated_to_its_own_asset_class():
    filter_helpers_start = HTML.index("function operationsForGroup(key){")
    filter_helpers_end = HTML.index("function operationGroupPagination(", filter_helpers_start)
    helpers = HTML[filter_helpers_start:filter_helpers_end]
    assert "operationGroupAssetFilters[key]" in helpers
    assert "String(op.tipo||'outros').toLowerCase()===key" in helpers
    assert "String(op.ticker||'').toLocaleUpperCase('pt-BR').includes(filter)" in helpers
    assert "operationGroupAssetFilters[key]=value" in helpers
    assert "input.dataset.operationGroupKey" in helpers


def test_operation_group_pagination_respects_its_own_ticker_filter():
    handler_start = HTML.index("function setOperationGroupPage(")
    handler_end = HTML.index("function operationGroupPagination(", handler_start)
    handler = HTML[handler_start:handler_end]
    assert "const rows=operationsForGroup(key);" in handler
    assert "operationAssetFilter" not in handler


def test_each_asset_filter_uses_its_own_input_and_keeps_cursor_while_typing():
    handler_start = HTML.index("function setOperationGroupAssetFilter(")
    handler_end = HTML.index("function setOperationGroupPage(", handler_start)
    handler = HTML[handler_start:handler_end]
    assert "function setOperationGroupAssetFilter(input)" in handler
    assert "input.dataset.operationGroupKey" in handler
    assert "operationGroupAssetFilters[key]=value" in handler
    assert "renderOperationsByType(operationGroupsData)" in handler
    assert "refreshedInput.focus()" in handler
    assert "refreshedInput.setSelectionRange(" in handler
    assert "decodeURIComponent(encodedKey)" not in handler
