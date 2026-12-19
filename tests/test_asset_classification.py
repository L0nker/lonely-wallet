"""Regression tests for canonical B3 ticker classification across wallet classes."""
from __future__ import annotations

import ast
import json
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def _function(name, namespace):
    node = next(
        node for node in TREE.body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    module = ast.Module(body=[node], type_ignores=[])
    ast.fix_missing_locations(module)
    exec(compile(module, str(ROOT / "app" / "main.py"), "exec"), namespace)
    return namespace[name]


class _Response:
    def __init__(self, rows):
        self.payload = {"stocks": rows}

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE integracao_estado(chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
        CREATE TABLE operacoes(id INTEGER PRIMARY KEY, ticker TEXT, tipo TEXT);
        CREATE TABLE saldos_importados(ticker TEXT, tipo TEXT);
        CREATE TABLE pluggy_position_snapshots(ticker TEXT, asset_type TEXT);
        CREATE TABLE proventos_api(ticker TEXT, tipo_ativo TEXT);
    """)
    return con


def test_brapi_metadata_distinguishes_fii_etf_stock_bdr_and_other_funds():
    international_etf = _function("_is_international_b3_etf", {})
    classify = _function("_brapi_asset_type_from_row", {
        "_is_international_b3_etf": international_etf
    })
    assert classify({"stock": "CPTS11", "type": "fund", "subType": "fii"}) == "fii"
    assert classify({"stock": "IVVB11", "type": "fund", "subType": "etf"}) == "internacional"
    assert classify({"stock": "BOVA11", "type": "fund", "subType": "etf"}) == "etf"
    assert classify({"stock": "PETR4", "type": "stock", "subType": "stock"}) == "acao"
    assert classify({"stock": "SANB11", "type": "stock", "subType": "unit"}) == "acao"
    assert classify({"stock": "BBDC34", "type": "bdr", "subType": "bdr"}) == "bdr"
    assert classify({"stock": "IFRA11", "type": "fund", "subType": "fi-infra"}) == "fundo"
    assert classify({"stock": "CPTS11", "type": "fund", "subType": "fii"}) != "etf"
    assert classify({"stock": "IVVB11", "type": "fund", "subType": "etf"}) != "fii"


def test_brapi_asset_catalog_loads_and_persists_full_market_metadata():
    con = _db()
    calls = []
    rows = [
        {"stock": "CPTS11", "type": "fund", "subType": "fii"},
        {"stock": "IVVB11", "type": "fund", "subType": "etf"},
        {"stock": "BOVA11", "type": "fund", "subType": "etf"},
        {"stock": "PETR4", "type": "stock", "subType": "stock"},
        {"stock": "BBDC34", "type": "bdr", "subType": "bdr"},
    ]

    def brapi_get(url, params=None, **kwargs):
        calls.append((url, params, kwargs))
        return _Response(rows)

    namespace = {
        "db": lambda: con,
        "time": time,
        "json": json,
        "sqlite3": sqlite3,
        "requests": SimpleNamespace(RequestException=Exception),
        "app": SimpleNamespace(logger=SimpleNamespace(info=lambda *args: None)),
        "safe_error_text": lambda exc, limit=120: str(exc)[:limit],
        "_brapi_get": brapi_get,
        "_variable_brapi_url": lambda path: "https://brapi.dev/api/" + path,
        "_variable_brapi_headers": lambda: {},
        "_brapi_asset_type_from_row": _function("_brapi_asset_type_from_row", {
            "_is_international_b3_etf": _function("_is_international_b3_etf", {})
        }),
    }
    catalog = _function("_brapi_asset_type_catalog", namespace)()

    assert catalog == {
        "CPTS11": "fii",
        "IVVB11": "internacional",
        "BOVA11": "etf",
        "PETR4": "acao",
        "BBDC34": "bdr",
    }
    assert len(calls) == 1
    assert calls[0][1]["limit"] == 2000
    assert "type" not in calls[0][1]
    assert "subType" not in calls[0][1]

    persisted = con.execute(
        "SELECT valor FROM integracao_estado WHERE chave='brapi_asset_type_catalog_v1'"
    ).fetchone()
    assert json.loads(persisted["valor"])["mapping"] == catalog
    assert _function("_brapi_asset_type_catalog", namespace)() == catalog
    assert len(calls) == 1


def test_exact_ticker_lookup_classifies_assets_missing_from_volume_catalog():
    con = _db()
    calls = []

    def brapi_get(_url, params=None, **_kwargs):
        calls.append(params)
        return _Response([
            {"stock": "CPTS11", "type": "fund", "subType": "fii"},
            {"stock": "CPTS11F", "type": "fund", "subType": "etf"},
        ])

    namespace = {
        "db": lambda: con,
        "time": time,
        "json": json,
        "re": __import__("re"),
        "sqlite3": sqlite3,
        "requests": SimpleNamespace(RequestException=Exception),
        "app": SimpleNamespace(logger=SimpleNamespace(info=lambda *args: None)),
        "safe_error_text": lambda exc, limit=120: str(exc)[:limit],
        "_brapi_get": brapi_get,
        "_variable_brapi_url": lambda path: "https://brapi.dev/api/" + path,
        "_variable_brapi_headers": lambda: {},
        "_brapi_asset_type_from_row": _function("_brapi_asset_type_from_row", {
            "_is_international_b3_etf": _function("_is_international_b3_etf", {})
        }),
        "_brapi_asset_type_catalog": lambda: {},
    }
    resolve = _function("_brapi_asset_type_for_ticker", namespace)

    assert resolve("CPTS11", {}) == "fii"
    assert calls == [{"search": "CPTS11", "limit": 50, "page": 1}]
    assert resolve("CPTS11", {}) == "fii"
    assert len(calls) == 1


def test_existing_operations_balances_snapshots_and_dividend_rows_are_reclassified():
    con = _db()
    con.executemany(
        "INSERT INTO operacoes(id,ticker,tipo) VALUES(?,?,?)",
        [(1, "CPTS11", "acao"), (2, "CPTS11", "acao"),
         (3, "IVVB11", "fii"), (4, "BOVA11", "fii"),
         (5, "PETR4", "acao")]
    )
    con.executemany(
        "INSERT INTO saldos_importados(ticker,tipo) VALUES(?,?)",
        [("CPTS11", "acao"), ("IVVB11", "fii"), ("BOVA11", "fii")]
    )
    con.executemany(
        "INSERT INTO pluggy_position_snapshots(ticker,asset_type) VALUES(?,?)",
        [("CPTS11", "acao"), ("IVVB11", "fii"), ("BOVA11", "fii")]
    )
    con.executemany(
        "INSERT INTO proventos_api(ticker,tipo_ativo) VALUES(?,?)",
        [("CPTS11", "acao"), ("IVVB11", "fii"), ("BOVA11", "fii")]
    )
    con.commit()

    namespace = {
        "db": lambda: con,
        "_brapi_asset_type_catalog": lambda: {
            "CPTS11": "fii", "IVVB11": "internacional",
            "BOVA11": "etf", "PETR4": "acao"
        },
        "_brapi_asset_type_for_ticker": lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("A migração em lote não deve fazer uma busca externa por ticker")
        ),
        "ASSET_TYPE_NORMALIZATION_LOCK": __import__("threading").Lock(),
        "json": json,
        "CACHE": {},
        "_invalidate_operation_dashboard_snapshot": lambda connection=None: None,
    }
    _function("_normalize_operation_asset_types_locked", namespace)
    normalize = _function("_normalize_operation_asset_types", namespace)
    launch_rows = [
        {"id": 1, "ticker": "CPTS11", "tipo": "acao"},
        {"id": 3, "ticker": "IVVB11", "tipo": "fii"},
        {"id": 4, "ticker": "BOVA11", "tipo": "fii"},
    ]

    changed = normalize(launch_rows)

    assert changed == 3
    assert [row["tipo"] for row in launch_rows] == ["fii", "internacional", "etf"]
    assert con.execute(
        "SELECT tipo FROM operacoes WHERE UPPER(ticker)='CPTS11' ORDER BY id"
    ).fetchall()[0]["tipo"] == "fii"
    assert con.execute(
        "SELECT DISTINCT tipo FROM saldos_importados WHERE UPPER(ticker)='CPTS11'"
    ).fetchone()["tipo"] == "fii"
    assert con.execute(
        "SELECT DISTINCT asset_type FROM pluggy_position_snapshots WHERE UPPER(ticker)='IVVB11'"
    ).fetchone()["asset_type"] == "internacional"
    assert con.execute(
        "SELECT DISTINCT tipo_ativo FROM proventos_api WHERE UPPER(ticker)='CPTS11'"
    ).fetchone()["tipo_ativo"] == "fii"
    assert con.execute(
        "SELECT valor FROM integracao_estado WHERE chave='pluggy_asset_class:CPTS11'"
    ).fetchone()["valor"] == "fii"


def test_asset_type_map_is_read_only_for_dashboard_and_background_callers():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE operacoes(ticker TEXT, tipo TEXT, status TEXT, id INTEGER);
        CREATE TABLE saldos_importados(ticker TEXT, tipo TEXT, data_base TEXT);
    """)
    con.executemany(
        "INSERT INTO operacoes(ticker,tipo,status,id) VALUES(?,?,?,?)",
        [("CPTS11", "fii", "executada", 1), ("PETR4", "acao", "executada", 2)]
    )
    con.executemany(
        "INSERT INTO saldos_importados(ticker,tipo,data_base) VALUES(?,?,?)",
        [("IVVB11", "internacional", "2026-12-19")]
    )
    con.commit()
    namespace = {
        "db": lambda: con,
        "snapshot_date_for": lambda: "2026-12-19",
        "_normalize_operation_asset_types": lambda: (_ for _ in ()).throw(
            AssertionError("Mapa de leitura não deve executar migração")
        ),
        "_brapi_asset_type_catalog": lambda: (_ for _ in ()).throw(
            AssertionError("Mapa de leitura não deve consultar BRAPI")
        ),
    }
    result = _function("_asset_type_map", namespace)()
    assert result == {"CPTS11": "fii", "PETR4": "acao", "IVVB11": "internacional"}


def test_bulk_normalization_uses_catalog_once_and_skips_per_ticker_network_lookup():
    source = MAIN[
        MAIN.index("def _normalize_operation_asset_types_locked("):
        MAIN.index("\ndef asset_type_for_ticker(", MAIN.index("def _normalize_operation_asset_types_locked("))
    ]
    assert "catalog = _brapi_asset_type_catalog()" in source
    assert "resolved = catalog.get(symbol)" in source
    assert "_brapi_asset_type_for_ticker(" not in source
    wrapper = MAIN[
        MAIN.index("def _normalize_operation_asset_types("):
        MAIN.index("\ndef _normalize_operation_asset_types_locked(", MAIN.index("def _normalize_operation_asset_types("))
    ]
    assert "ASSET_TYPE_NORMALIZATION_LOCK.acquire(blocking=False)" in wrapper
    assert "ASSET_TYPE_NORMALIZATION_LOCK.release()" in wrapper


def test_b3_import_prefers_official_ticker_class_over_conflicting_sheet_suffix():
    source = MAIN[MAIN.index("def _b3_asset(product):"):MAIN.index("\n\nMAX_B3_UPLOAD_BYTES", MAIN.index("def _b3_asset(product):"))]
    namespace = {
        "re": __import__("re"),
        "_b3_normalize": lambda value: str(value or "").strip().lower().replace(" ", "_"),
        "_brapi_asset_type_for_ticker": lambda ticker: {
            "CPTS11": "fii", "IVVB11": "internacional"
        }.get(ticker),
    }
    _function("_b3_asset", namespace)
    assert namespace["_b3_asset"]("CPTS11 - acao") == ("CPTS11", "fii")
    assert namespace["_b3_asset"]("IVVB11 - etf") == ("IVVB11", "internacional")


def test_operations_page_and_new_manual_launch_use_canonical_classification():
    get_route = MAIN[MAIN.index("def operacoes():"):MAIN.index("\ndef clear_seed_snapshot_when_empty", MAIN.index("def operacoes():"))]
    assert "_normalize_operation_asset_types(items)" in get_route
    validator = MAIN[MAIN.index("def valid_operation(data):"):MAIN.index("\n\n@app.route('/api/health'", MAIN.index("def valid_operation(data):"))]
    assert "if lado == 'compra':" in validator
    assert "market_type = _brapi_asset_type_for_ticker(ticker)" in validator
    assert "tipo = market_type" in validator

    portfolio = MAIN[MAIN.index("def carteira("):MAIN.index("\ndef _patrimony_classification_cache_read", MAIN.index("def carteira("))]
    assert "_normalize_operation_asset_types()" not in portfolio
    asset_map = MAIN[MAIN.index("def _asset_type_map():"):MAIN.index("\ndef _fetch_brapi_dividend_events", MAIN.index("def _asset_type_map():"))]
    assert "_normalize_operation_asset_types()" not in asset_map
    assert "_brapi_asset_type_catalog" not in asset_map
    assert "_brapi_asset_type_for_ticker" not in asset_map
