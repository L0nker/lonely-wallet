"""Regression coverage for immutable Pluggy opening positions and launch replay."""
import ast
import datetime as dt
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _helpers(con):
    tree = ast.parse(MAIN)
    wanted = {
        "_timestamp_after",
        "_operation_after_pluggy_snapshot",
        "_pluggy_position_baseline",
        "_operation_baseline_for_pluggy_row",
        "_operation_after_pluggy_baseline",
        "_quantity_as_of_excluding",
    }
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in wanted
    ]
    namespace = {
        "json": json,
        "datetime": dt.datetime,
        "TZ": dt.timezone(dt.timedelta(hours=-3)),
        "db": lambda: con,
        "snapshot_date_for": lambda _cutoff: None,
        "imported_balance": lambda *_args: None,
    }
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE pluggy_items(item_id TEXT PRIMARY KEY, active INTEGER NOT NULL);
        CREATE TABLE pluggy_position_snapshots(
            item_id TEXT, investment_id TEXT, ticker TEXT, asset_type TEXT,
            quantity REAL, amount_original REAL, balance REAL, snapshot_at TEXT,
            baseline_at TEXT, baseline_quantity REAL, baseline_amount_original REAL,
            baseline_balance REAL
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY, item_id TEXT, investment_id TEXT,
            ticker TEXT, imported_operation_id INTEGER
        );
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY, ticker TEXT, tipo TEXT, lado TEXT, quantidade REAL,
            preco REAL, data TEXT, status TEXT, data_registro TEXT, data_execucao TEXT,
            detalhes TEXT
        );
    """)
    con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('item-a',1)")
    return con


def _snapshot(con, item, investment, baseline_at, baseline_quantity, current_quantity=None):
    current_quantity = baseline_quantity if current_quantity is None else current_quantity
    con.execute("""
        INSERT INTO pluggy_position_snapshots(
            item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,
            snapshot_at,baseline_at,baseline_quantity,baseline_amount_original,baseline_balance
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
    """, (item, investment, "ABCD11", "fii", current_quantity, baseline_quantity * 10,
          current_quantity * 11, baseline_at, baseline_at, baseline_quantity,
          baseline_quantity * 10, baseline_quantity * 11))


def _operation(con, operation_id, item, investment, transaction_id, side, quantity, trade_timestamp):
    trade_date = trade_timestamp[:10]
    details = {
        "origem": "Pluggy",
        "item_id": item,
        "investment_id": investment,
        "pluggy_transaction_id": transaction_id,
        "pluggy_trade_date": trade_date,
        "pluggy_trade_timestamp": trade_timestamp,
    }
    con.execute("""
        INSERT INTO operacoes(
            id,ticker,tipo,lado,quantidade,preco,data,status,data_registro,data_execucao,detalhes
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
    """, (operation_id, "ABCD11", "fii", side, quantity, 10, trade_date, "executada",
          trade_timestamp, trade_timestamp, json.dumps(details)))
    con.execute("""
        INSERT INTO pluggy_investment_transactions(
            transaction_id,item_id,investment_id,ticker,imported_operation_id
        ) VALUES(?,?,?,?,?)
    """, (transaction_id, item, investment, "ABCD11", operation_id))


def test_new_provider_snapshots_do_not_change_quantity_without_a_launch():
    con = _db()
    _snapshot(con, "item-a", "inv-a", "2026-12-16T10:00:00-03:00", 100, current_quantity=145)
    _operation(con, 1, "item-a", "inv-a", "buy-20", "compra", 20, "2026-12-17T11:00:00-03:00")
    _operation(con, 2, "item-a", "inv-a", "sell-10", "venda", 10, "2026-12-18T11:00:00-03:00")
    helpers = _helpers(con)
    quantity = helpers["_quantity_as_of_excluding"]("ABCD11", "2026-12-19")
    assert quantity == 110


def test_replay_uses_each_investment_baseline_not_the_earliest_ticker_baseline():
    con = _db()
    _snapshot(con, "item-a", "inv-a", "2026-12-16T10:00:00-03:00", 100)
    con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('item-b',1)")
    _snapshot(con, "item-b", "inv-b", "2026-12-18T15:00:00-03:00", 50)
    # This operation is newer than inv-a's baseline but already included in inv-b's later baseline.
    _operation(con, 1, "item-b", "inv-b", "buy-already-in-baseline", "compra", 12, "2026-12-17T11:00:00-03:00")
    # This operation belongs to inv-a and is truly newer than its own baseline.
    _operation(con, 2, "item-a", "inv-a", "buy-after-baseline", "compra", 7, "2026-12-17T12:00:00-03:00")
    helpers = _helpers(con)
    quantity = helpers["_quantity_as_of_excluding"]("ABCD11", "2026-12-19")
    assert quantity == 157


def test_same_day_pluggy_trade_after_baseline_is_counted_using_provider_timestamp():
    con = _db()
    _snapshot(con, "item-a", "inv-a", "2026-12-16T10:00:00-03:00", 100)
    _operation(con, 1, "item-a", "inv-a", "same-day-after", "compra", 5, "2026-12-16T11:30:00-03:00")
    _operation(con, 2, "item-a", "inv-a", "same-day-before", "compra", 9, "2026-12-16T09:00:00-03:00")
    helpers = _helpers(con)
    quantity = helpers["_quantity_as_of_excluding"]("ABCD11", "2026-12-19")
    assert quantity == 105


def test_date_only_trade_on_baseline_day_is_not_replayed():
    con = _db()
    _snapshot(con, "item-a", "inv-a", "2026-12-16T10:00:00-03:00", 100)
    details = {
        "origem": "Pluggy", "item_id": "item-a", "investment_id": "inv-a",
        "pluggy_transaction_id": "buy-date-only", "pluggy_trade_date": "2026-12-16",
        "pluggy_trade_timestamp": "",
    }
    con.execute("""
        INSERT INTO operacoes(
            id,ticker,tipo,lado,quantidade,preco,data,status,data_registro,data_execucao,detalhes
        ) VALUES(1,'ABCD11','fii','compra',8,10,'2026-12-16','executada',
                 '2026-12-16','2026-12-16T10:00:00-03:00',?)
    """, (json.dumps(details),))
    helpers = _helpers(con)
    quantity = helpers["_quantity_as_of_excluding"]("ABCD11", "2026-12-19")
    assert quantity == 100
