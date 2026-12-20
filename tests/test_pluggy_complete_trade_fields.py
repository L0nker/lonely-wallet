"""Behavioral regression tests for complete Pluggy trades and cost-known positions."""
import ast
import json
import math
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def _nodes(*names):
    wanted = set(names)
    return [
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted
    ]


def _trade_connection():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY,item_id TEXT,investment_id TEXT,ticker TEXT,
            transaction_date TEXT,description TEXT,movement_type TEXT,quantity REAL,
            unit_value REAL,amount REAL,import_state TEXT,imported_operation_id INTEGER,
            import_reason TEXT NOT NULL DEFAULT '',reviewed_at TEXT NOT NULL DEFAULT '',raw_json TEXT,updated_at TEXT
        );
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,ticker TEXT,tipo TEXT,lado TEXT,
            quantidade REAL,preco REAL,data TEXT,custos REAL,status TEXT,
            data_registro TEXT,data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE pluggy_imported_events(
            external_id TEXT,event_type TEXT,ticker TEXT,event_date TEXT,amount REAL,
            target_id INTEGER,import_state TEXT,created_at TEXT
        );
    """)
    return con


def _trade_importer(con):
    names = (
        "_pluggy_trade_positive_value", "_pluggy_trade_values", "_pluggy_trade_import_reason",
        "_pluggy_import_investment_transaction",
    )
    namespace = {
        "json": json, "math": math, "db": lambda: con,
        "_refine_pluggy_asset_type": lambda _investment: "acao",
        "_pluggy_ticker": lambda investment: str(investment.get("code") or "").upper(),
        "_pluggy_date": lambda value: str(value or "")[:10] or None,
        "_pluggy_expenses_total": lambda _movement: 0.0,
        "_PLUGGY_VARIABLE_ASSET_TYPES": {"acao", "fii", "etf", "bdr"},
        "_pluggy_reconcile_variable_manual_operation": lambda *_args: None,
        "_is_pluggy_income_movement": lambda *_args: False,
        "_normalize_provento_category": lambda *_args: "",
        "_pluggy_amount_candidates": lambda *_args, **_kwargs: [],
        "_pluggy_income_receipt_amount": lambda *_args, **_kwargs: 0.0,
        "_mark_matching_api_forecast_paid": lambda *_args, **_kwargs: None,
    }
    exec(compile(ast.Module(body=_nodes(*names), type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _sample_investment():
    return {"id": "investment-itsa4", "code": "ITSA4", "type": "EQUITY", "subtype": "STOCK"}


def _sample_movement(**updates):
    movement = {"id": "trade-1", "type": "BUY", "tradeDate": "2026-12-04",
                "quantity": 8, "value": 12.68}
    movement.update(updates)
    return movement


def test_buy_with_quantity_and_unit_price_creates_ledger_row_and_estimates_total():
    con = _trade_connection()
    importer = _trade_importer(con)
    result = importer["_pluggy_import_investment_transaction"](
        "item-1", _sample_investment(), _sample_movement(), "2026-12-19T12:00:00-03:00"
    )
    assert result == "imported_operation"
    operation = con.execute("SELECT * FROM operacoes").fetchone()
    assert operation["data"] == "2026-12-04"
    assert operation["ticker"] == "ITSA4"
    assert operation["lado"] == "compra"
    assert operation["quantidade"] == 8
    assert operation["preco"] == 12.68
    assert json.loads(operation["detalhes"])["valor_bruto"] == 101.44
    tx = con.execute("SELECT unit_value,amount,import_state FROM pluggy_investment_transactions").fetchone()
    assert tx["unit_value"] == 12.68 and tx["amount"] == 101.44
    assert tx["import_state"] == "imported_operation"


def test_buy_with_quantity_only_stays_pending_with_reason_and_does_not_create_operation():
    con = _trade_connection()
    importer = _trade_importer(con)
    pending_node = next(node for node in TREE.body
                        if isinstance(node, ast.FunctionDef) and node.name == "pluggy_movimentacoes_pendentes")
    pending_namespace = {
        "json": json, "db": lambda: con,
        "_pluggy_trade_values": importer["_pluggy_trade_values"],
        "_pluggy_trade_import_reason": importer["_pluggy_trade_import_reason"],
    }
    exec(compile(ast.Module(body=[pending_node], type_ignores=[]), "app/main.py", "exec"), pending_namespace)
    result = importer["_pluggy_import_investment_transaction"](
        "item-1", _sample_investment(), _sample_movement(value=None, amount=None),
        "2026-12-19T12:00:00-03:00"
    )
    assert result == "imported_only"
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    tx = con.execute("SELECT import_state,import_reason FROM pluggy_investment_transactions").fetchone()
    assert tx["import_state"] == "imported_only"
    assert "Preço unitário ausente" in tx["import_reason"]
    assert "Total ausente" in tx["import_reason"]
    pending = pending_namespace["pluggy_movimentacoes_pendentes"](con)
    assert len(pending) == 1 and pending[0]["motivo"] == tx["import_reason"]


def test_buy_with_quantity_and_amount_without_unit_price_estimates_price():
    con = _trade_connection()
    importer = _trade_importer(con)
    result = importer["_pluggy_import_investment_transaction"](
        "item-1", _sample_investment(), _sample_movement(value=None, amount=101.44),
        "2026-12-19T12:00:00-03:00"
    )
    assert result == "imported_operation"
    operation = con.execute("SELECT data,quantidade,preco,detalhes FROM operacoes").fetchone()
    assert operation["data"] == "2026-12-04"
    assert operation["quantidade"] == 8
    assert operation["preco"] == 12.68
    assert json.loads(operation["detalhes"])["valor_bruto"] == 101.44


def test_trade_reason_reports_every_missing_required_field():
    importer = _trade_importer(_trade_connection())
    reason = importer["_pluggy_trade_import_reason"]("", "", "", 0, 0, 0)
    for expected in ("Data ausente", "Ativo/ticker ausente", "Operação ausente",
                     "Quantidade ausente", "Preço unitário ausente", "Total ausente"):
        assert expected in reason


def _position_namespace(con):
    names = ("_position_purchase_cost", "_position_priced_quantity",
             "_position_average_purchase_price", "_position_purchase_cost_for_ticker",
             "posicao", "_quantity_as_of_excluding")
    namespace = {
        "db": lambda: con, "datetime": datetime, "TZ": timezone.utc, "json": json,
        "snapshot_date_for": lambda _cutoff=None: None,
        "imported_balance": lambda *_args: None, "math": math,
        "_operation_after_pluggy_snapshot": lambda *_args: True,
    }
    exec(compile(ast.Module(body=_nodes(*names), type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _position_connection():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,ticker TEXT,tipo TEXT,lado TEXT,
            quantidade REAL,preco REAL,data TEXT,custos REAL,status TEXT,
            data_registro TEXT,data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE pluggy_position_snapshots(
            item_id TEXT,investment_id TEXT,ticker TEXT,asset_type TEXT,quantity REAL,
            amount_original REAL,balance REAL,snapshot_at TEXT,baseline_at TEXT
        );
        CREATE TABLE pluggy_items(item_id TEXT,active INTEGER);
    """)
    con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('item-1',1)")
    return con


def _insert_operation(con, side, quantity, price):
    con.execute(
        "INSERT INTO operacoes(ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        ("ITSA4", "acao", side, quantity, price, "2026-12-04", 0, "executada",
         "2026-12-04", "2026-12-04T10:00:00-03:00", "{}")
    )


def test_itsa4_eight_costed_shares_ignore_nine_legacy_unpriced_snapshot_shares():
    con = _position_connection()
    _insert_operation(con, "compra", 8, 12.68)
    con.execute(
        "INSERT INTO pluggy_position_snapshots VALUES(?,?,?,?,?,?,?,?,?)",
        ("item-1", "investment-1", "ITSA4", "acao", 9, 0, 115.0,
         "2026-12-19T10:00:00-03:00", "2026-12-19T10:00:00-03:00")
    )
    helpers = _position_namespace(con)
    quantity, average = helpers["posicao"]("ITSA4", "2026-12-31")
    total_quantity, invested, priced_quantity = helpers["_position_purchase_cost_for_ticker"](
        "ITSA4", "2026-12-31"
    )
    raw_quantity = helpers["_quantity_as_of_excluding"]("ITSA4", "2026-12-31")
    assert (quantity, average) == (8, 12.68)
    assert (total_quantity, priced_quantity, invested, raw_quantity) == (8, 8, 101.44, 8)
    assert round(quantity * average, 2) == invested


def test_sale_larger_than_known_position_never_makes_quantity_negative():
    con = _position_connection()
    _insert_operation(con, "compra", 8, 12.68)
    _insert_operation(con, "venda", 11, 13.0)
    quantity, average = _position_namespace(con)["posicao"]("ITSA4", "2026-12-31")
    assert quantity == 0
    assert average == 0

