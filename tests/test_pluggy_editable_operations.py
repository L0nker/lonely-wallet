"""Regression coverage for editable Pluggy operations, tombstones and snapshot dates."""
import ast
import json
import math
import sqlite3
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
TZ = ZoneInfo("America/Sao_Paulo")


def _function(name):
    return next(node for node in TREE.body
                if isinstance(node, ast.FunctionDef) and node.name == name)


def _database():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY,ticker TEXT,tipo TEXT,lado TEXT,quantidade REAL,
            preco REAL,data TEXT,custos REAL,status TEXT,data_registro TEXT,
            data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY,item_id TEXT,investment_id TEXT,ticker TEXT,
            transaction_date TEXT,description TEXT,movement_type TEXT,quantity REAL,
            unit_value REAL,amount REAL,import_state TEXT,imported_operation_id INTEGER,
            import_reason TEXT,raw_json TEXT,updated_at TEXT,reviewed_at TEXT DEFAULT ''
        );
        CREATE TABLE pluggy_items(item_id TEXT PRIMARY KEY,active INTEGER DEFAULT 1);
        CREATE TABLE pluggy_position_snapshots(
            item_id TEXT,investment_id TEXT,ticker TEXT,asset_type TEXT,quantity REAL,
            amount_original REAL,balance REAL,snapshot_at TEXT,baseline_at TEXT
        );
    """)
    return con


def _add_pluggy_operation(con, operation_id=1, transaction_id="tx-1",
                          quantity=10, price=20, costs=0.5,
                          trade_date="2026-12-04", displayed_date=None):
    displayed_date = displayed_date or trade_date
    details = {
        "origem": "Pluggy",
        "pluggy_transaction_id": transaction_id,
        "pluggy_trade_date": trade_date,
        "pluggy_trade_timestamp": trade_date + "T14:00:00Z",
        "item_id": "item-1",
        "investment_id": "investment-1",
    }
    con.execute(
        """INSERT INTO operacoes
           (id,ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,
            data_execucao,detalhes)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (operation_id, "PETR4", "acao", "compra", quantity, price, displayed_date,
         costs, "executada", displayed_date, displayed_date + "T10:00:00-03:00",
         json.dumps(details)),
    )
    con.execute(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,item_id,investment_id,ticker,transaction_date,description,
            movement_type,quantity,unit_value,amount,import_state,imported_operation_id,
            import_reason,raw_json,updated_at,reviewed_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (transaction_id, "item-1", "investment-1", "PETR4", trade_date, "Buy",
         "BUY", quantity, price, quantity * price, "imported_operation", operation_id,
         "", json.dumps({"id": transaction_id, "type": "BUY",
                         "tradeDate": trade_date + "T14:00:00Z",
                         "quantity": quantity, "value": price,
                         "amount": quantity * price}),
         "2026-12-19T10:00:00-03:00", ""),
    )
    con.commit()


def _route_harness(con, break_sales=False):
    app = Flask("pluggy-editable-operation-tests")
    sales_calls = []

    def validate_sale(ticker, day, delta, excluded, start_date=None):
        sales_calls.append((ticker, day, delta, set(excluded or set())))
        return bool(break_sales)

    namespace = {
        "app": app,
        "db": lambda: con,
        "request": request,
        "jsonify": jsonify,
        "json": json,
        "math": math,
        "date": date,
        "datetime": datetime,
        "TZ": TZ,
        "time": time,
        "MARKET_OPEN": time(10, 0),
        "MARKET_CLOSE": time(17, 0),
        "b3_holidays": lambda _year: set(),
        "next_b3_session": lambda value: value,
        "json_error": lambda message, status=400: (jsonify(ok=False, error=message), status),
        "sale_breaks_future_position": validate_sale,
        "clear_seed_snapshot_when_empty": lambda: None,
        "_invalidate_operation_dashboard_snapshot": lambda *_args, **_kwargs: None,
        "CACHE": {},
        "asset_type_for_ticker": lambda _ticker, _day: "acao",
        "create_predelete_backup": lambda: "backup-test",
    }
    nodes = [
        _function("_operation_datetime_in_sao_paulo"),
        _function("_operation_effective_date"),
        _function("is_pluggy_operation"),
        _function("_pluggy_mark_transaction_removed"),
        _function("delete_operacao"),
        _function("excluir_operacoes_em_massa"),
    ]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    return app, namespace, sales_calls


def _call(app, function, path, method, payload=None, *args):
    with app.test_request_context(path, method=method, json=payload):
        result = function(*args)
    response, status = result if isinstance(result, tuple) else (result, 200)
    return response.get_json(), status


def _importer(con):
    node = _function("_pluggy_import_investment_transaction")
    namespace = {
        "json": json,
        "db": lambda: con,
        "_pluggy_date": lambda value: str(value or "")[:10] or None,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace[node.name]


def _pending(con):
    node = _function("pluggy_movimentacoes_pendentes")
    namespace = {"json": json, "db": lambda: con, "math": math}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace[node.name](con)


def test_put_edits_pluggy_operation_and_next_sync_preserves_financial_fields_and_source_date():
    con = _database()
    _add_pluggy_operation(con)
    app, namespace, _sales_calls = _route_harness(con)
    payload = {
        "ticker": "PETR4", "tipo": "acao", "lado": "compra",
        "quantidade": 13, "preco": 24.5, "custos": 3.25,
        "data": "2026-12-08", "data_hora": "2026-12-08T11:15",
    }

    body, status = _call(app, namespace["delete_operacao"],
                         "/api/operacoes/1", "PUT", payload, 1)
    assert status == 200 and body["ok"] is True
    edited = con.execute(
        "SELECT quantidade,preco,custos,data,detalhes FROM operacoes WHERE id=1"
    ).fetchone()
    details = json.loads(edited["detalhes"])
    assert tuple(edited[:4]) == (13, 24.5, 3.25, "2026-12-08")
    assert details["editado_pelo_usuario"] is True
    assert details["editado_em"]
    assert details["pluggy_trade_date"] == "2026-12-04"
    assert details["pluggy_trade_timestamp"] == "2026-12-04T14:00:00Z"
    assert details["pluggy_transaction_id"] == "tx-1"
    assert details["item_id"] == "item-1"
    assert details["investment_id"] == "investment-1"

    source_before = con.execute(
        "SELECT transaction_date,quantity,unit_value,amount,raw_json "
        "FROM pluggy_investment_transactions WHERE transaction_id='tx-1'"
    ).fetchone()
    result = _importer(con)(
        "item-1",
        {"id": "investment-1", "code": "PETR4", "type": "EQUITY"},
        {"id": "tx-1", "type": "BUY", "tradeDate": "2026-12-04T14:00:00Z",
         "quantity": 10, "value": 20, "amount": 200},
        "2026-12-20T08:00:00-03:00",
    )
    assert result == "imported_operation"
    after = con.execute(
        "SELECT quantidade,preco,custos,data,detalhes FROM operacoes WHERE id=1"
    ).fetchone()
    assert tuple(after[:4]) == (13, 24.5, 3.25, "2026-12-08")
    after_details = json.loads(after["detalhes"])
    assert after_details["editado_pelo_usuario"] is True
    assert after_details["pluggy_trade_date"] == "2026-12-04"
    source_after = con.execute(
        "SELECT transaction_date,quantity,unit_value,amount,raw_json "
        "FROM pluggy_investment_transactions WHERE transaction_id='tx-1'"
    ).fetchone()
    assert tuple(source_after) == tuple(source_before)
    con.close()


def test_delete_pluggy_operation_marks_terminal_tombstone_and_sync_never_recreates_it():
    con = _database()
    _add_pluggy_operation(con)
    app, namespace, _sales_calls = _route_harness(con)

    body, status = _call(app, namespace["delete_operacao"],
                         "/api/operacoes/1", "DELETE", None, 1)
    assert status == 200 and body["ok"] is True
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    transaction = con.execute(
        "SELECT import_state,imported_operation_id,import_reason "
        "FROM pluggy_investment_transactions WHERE transaction_id='tx-1'"
    ).fetchone()
    assert transaction["import_state"] == "removed_by_user"
    assert transaction["imported_operation_id"] is None
    assert "reimportação bloqueada" in transaction["import_reason"]

    result = _importer(con)(
        "item-1",
        {"id": "investment-1", "code": "PETR4", "type": "EQUITY"},
        {"id": "tx-1", "type": "BUY", "tradeDate": "2026-12-04T14:00:00Z",
         "quantity": 10, "value": 20, "amount": 200},
        "2026-12-20T08:00:00-03:00",
    )
    assert result == "removed_by_user"
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    assert _pending(con) == []
    con.close()


def test_bulk_delete_marks_pluggy_transactions_removed_for_asset_scope():
    con = _database()
    _add_pluggy_operation(con)
    app, namespace, _sales_calls = _route_harness(con)

    body, status = _call(
        app, namespace["excluir_operacoes_em_massa"],
        "/api/operacoes/gerenciar", "DELETE",
        {"escopo": "ativo", "tipo": "acao", "ticker": "PETR4", "confirmar": True},
    )
    assert status == 200 and body["ok"] is True and body["excluidos"] == 1
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    transaction = con.execute(
        "SELECT import_state,imported_operation_id FROM pluggy_investment_transactions "
        "WHERE transaction_id='tx-1'"
    ).fetchone()
    assert tuple(transaction) == ("removed_by_user", None)
    con.close()


def test_pluggy_edit_and_delete_still_return_409_when_they_break_a_later_sale():
    con = _database()
    _add_pluggy_operation(con)
    app, namespace, calls = _route_harness(con, break_sales=True)
    payload = {
        "ticker": "PETR4", "tipo": "acao", "lado": "compra",
        "quantidade": 5, "preco": 20, "custos": 0,
        "data": "2026-12-08", "data_hora": "2026-12-08T11:15",
    }

    body, status = _call(app, namespace["delete_operacao"],
                         "/api/operacoes/1", "PUT", payload, 1)
    assert status == 409 and body["ok"] is False
    body, status = _call(app, namespace["delete_operacao"],
                         "/api/operacoes/1", "DELETE", None, 1)
    assert status == 409 and body["ok"] is False
    assert len(calls) == 2
    assert con.execute("SELECT COUNT(*) FROM operacoes WHERE id=1").fetchone()[0] == 1
    assert con.execute(
        "SELECT import_state FROM pluggy_investment_transactions WHERE transaction_id='tx-1'"
    ).fetchone()[0] == "imported_operation"
    con.close()


def test_bulk_delete_route_includes_pluggy_operations_and_uses_the_same_sale_validation():
    start = SOURCE.index("def excluir_operacoes_em_massa():")
    end = SOURCE.index("@app.route('/api/operacoes/<int:op_id>'", start)
    route = SOURCE[start:end]
    assert "ids=[int(r['id']) for r in all_rows]" in route
    assert "ids=[int(r['id']) for r in asset_rows]" in route
    assert "_pluggy_mark_transaction_removed(row, con)" in route
    assert "sale_breaks_future_position(ticker, first_day, 0.0, set(ids))" in route


def test_costless_snapshot_uses_original_pluggy_trade_date_after_user_changes_visible_date():
    con = _database()
    con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('item-1',1)")
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           (item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,
            snapshot_at,baseline_at)
           VALUES('item-1','investment-1','PETR4','acao',100,0,2000,
                  '2026-12-15T08:00:00-03:00','2026-12-03T08:00:00-03:00')"""
    )
    _add_pluggy_operation(
        con, quantity=10, price=20, costs=0.5,
        trade_date="2026-12-04", displayed_date="2026-12-04",
    )
    edit_app, edit_namespace, _calls = _route_harness(con)
    edited_body, edited_status = _call(
        edit_app, edit_namespace["delete_operacao"], "/api/operacoes/1", "PUT",
        {"ticker": "PETR4", "tipo": "acao", "lado": "compra",
         "quantidade": 14, "preco": 25, "custos": 1.2,
         "data": "2026-12-15", "data_hora": "2026-12-15T11:00"}, 1,
    )
    assert edited_status == 200 and edited_body["ok"] is True
    namespace = {
        "json": json, "datetime": datetime, "TZ": TZ,
        "db": lambda: con,
        "snapshot_date_for": lambda _cutoff: "2026-12-03",
        "imported_balance": lambda _ticker, _cutoff: {
            "quantidade": 100, "preco_medio": 20,
        },
    }
    nodes = [
        _function("_timestamp_after"),
        _function("_operation_after_pluggy_snapshot"),
        _function("_quantity_as_of_excluding"),
    ]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    quantity = namespace["_quantity_as_of_excluding"]("PETR4", "2026-12-10")
    assert quantity == 114

    con.execute("UPDATE operacoes SET data=? WHERE id=1", ("2026-12-07",))
    details = json.loads(con.execute("SELECT detalhes FROM operacoes WHERE id=1").fetchone()[0])
    details["pluggy_trade_date"] = "2026-12-02"
    con.execute("UPDATE operacoes SET detalhes=? WHERE id=1", (json.dumps(details),))
    con.commit()
    assert namespace["_quantity_as_of_excluding"]("PETR4", "2026-12-10") == 100
    con.close()


def test_costed_snapshot_remains_authoritative_and_imported_transaction_is_not_double_counted():
    con = _database()
    con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('item-1',1)")
    con.execute(
        """INSERT INTO pluggy_position_snapshots
           (item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,
            snapshot_at,baseline_at)
           VALUES('item-1','investment-1','PETR4','acao',100,1800,2000,
                  '2026-12-08T18:00:00-03:00','2026-12-03T08:00:00-03:00')"""
    )
    _add_pluggy_operation(
        con, quantity=10, price=20, costs=0.5,
        trade_date="2026-12-04", displayed_date="2026-12-04",
    )
    edit_app, edit_namespace, _calls = _route_harness(con)
    edited_body, edited_status = _call(
        edit_app, edit_namespace["delete_operacao"], "/api/operacoes/1", "PUT",
        {"ticker": "PETR4", "tipo": "acao", "lado": "compra",
         "quantidade": 14, "preco": 25, "custos": 1.2,
         "data": "2026-12-10", "data_hora": "2026-12-10T11:00"}, 1,
    )
    assert edited_status == 200 and edited_body["ok"] is True
    namespace = {
        "json": json, "datetime": datetime, "TZ": TZ,
        "db": lambda: con,
        "snapshot_date_for": lambda _cutoff: "2026-12-03",
        "imported_balance": lambda _ticker, _cutoff: {
            "quantidade": 100, "preco_medio": 20,
        },
    }
    nodes = [
        _function("_timestamp_after"),
        _function("_operation_after_pluggy_snapshot"),
        _function("_quantity_as_of_excluding"),
    ]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    assert namespace["_quantity_as_of_excluding"]("PETR4", "2026-12-10") == 100
    con.close()


def test_launch_table_shows_edit_delete_and_origin_badge_without_readonly_copy():
    assert "Somente leitura" not in HTML
    assert "Lançamentos importados pela Pluggy são somente leitura" not in HTML
    assert "Origem · Pluggy · " in HTML
    assert "' · editado'" in HTML
    assert "Editar lançamento" in HTML
    assert "removeOperation(" in HTML
    assert "escapeHTML(source)" in HTML
    manager_start = HTML.index("function renderOperationManager")
    manager_end = HTML.index("async function removeManagedOperation", manager_start)
    manager = HTML[manager_start:manager_end]
    assert "isPluggyOperation(o)?" not in manager
    assert "Somente leitura" not in manager
    assert "selected.filter(x=>!isPluggyOperation(x))" not in HTML
    assert "editados pelo usuário" in HTML.lower()


def test_delete_legacy_pluggy_operation_without_transaction_row_creates_tombstone():
    con = _database()
    details = {
        "origem": "Pluggy",
        "pluggy_transaction_id": "legacy-tx",
        "pluggy_trade_date": "2026-12-04",
        "item_id": "item-legacy",
        "investment_id": "investment-legacy",
    }
    con.execute(
        """INSERT INTO operacoes
           (id,ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,
            data_execucao,detalhes)
           VALUES(9,'PETR4','acao','compra',4,20,'2026-12-04',0,'executada',
                  '2026-12-04','2026-12-04T10:00:00-03:00',?)""",
        (json.dumps(details),),
    )
    con.commit()
    app, namespace, _calls = _route_harness(con)
    body, status = _call(app, namespace["delete_operacao"],
                         "/api/operacoes/9", "DELETE", None, 9)
    assert status == 200 and body["ok"] is True
    tombstone = con.execute(
        "SELECT import_state,imported_operation_id,item_id,investment_id "
        "FROM pluggy_investment_transactions WHERE transaction_id='legacy-tx'"
    ).fetchone()
    assert tuple(tombstone) == ("removed_by_user", None, "item-legacy", "investment-legacy")
    assert _importer(con)(
        "item-legacy",
        {"id": "investment-legacy", "code": "PETR4", "type": "EQUITY"},
        {"id": "legacy-tx", "type": "BUY", "tradeDate": "2026-12-04",
         "quantity": 4, "value": 20, "amount": 80},
        "2026-12-20T08:00:00-03:00",
    ) == "removed_by_user"
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    con.close()


def test_sync_preserves_edited_matched_existing_operation_too():
    con = _database()
    _add_pluggy_operation(con, quantity=10, price=20, costs=0.5)
    con.execute(
        "UPDATE pluggy_investment_transactions SET import_state='matched_existing' "
        "WHERE transaction_id='tx-1'"
    )
    details = json.loads(con.execute(
        "SELECT detalhes FROM operacoes WHERE id=1"
    ).fetchone()[0])
    details["editado_pelo_usuario"] = True
    details["editado_em"] = "2026-12-19T17:00:00-03:00"
    con.execute(
        "UPDATE operacoes SET quantidade=12,preco=21.75,custos=2.5,data='2026-12-08',detalhes=? "
        "WHERE id=1", (json.dumps(details),)
    )
    con.commit()

    result = _importer(con)(
        "item-1",
        {"id": "investment-1", "code": "PETR4", "type": "EQUITY"},
        {"id": "tx-1", "type": "BUY", "tradeDate": "2026-12-04T14:00:00Z",
         "quantity": 10, "value": 20, "amount": 200},
        "2026-12-20T08:00:00-03:00",
    )
    assert result == "matched_existing"
    operation = con.execute(
        "SELECT quantidade,preco,custos,data,detalhes FROM operacoes WHERE id=1"
    ).fetchone()
    assert tuple(operation[:4]) == (12, 21.75, 2.5, "2026-12-08")
    metadata = json.loads(operation["detalhes"])
    assert metadata["editado_pelo_usuario"] is True
    assert metadata["pluggy_trade_date"] == "2026-12-04"
    assert con.execute(
        "SELECT import_state,imported_operation_id FROM pluggy_investment_transactions "
        "WHERE transaction_id='tx-1'"
    ).fetchone()[:] == ("matched_existing", 1)
    con.close()



def test_pluggy_results_reads_more_than_one_hundred_pages():
    calls = []
    def fake_request(method, path, params=None):
        calls.append(params["page"])
        return {"results": [{"page": params["page"]}], "totalPages": 101}
    node = _function("_pluggy_results")
    namespace = {"_pluggy_request": fake_request, "PLUGGY_MAX_RESULT_PAGES": 1000}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    rows = namespace["_pluggy_results"]("/investments")
    assert len(rows) == 101
    assert calls == list(range(1, 102))


def test_pluggy_results_rejects_unsafe_page_count_instead_of_silent_partial_import():
    import pytest
    node = _function("_pluggy_results")
    calls = []
    def fake_request(method, path, params=None):
        calls.append(params["page"])
        return {"results": [{"id": 1}], "totalPages": 1001}
    namespace = {"_pluggy_request": fake_request, "PLUGGY_MAX_RESULT_PAGES": 1000}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    with pytest.raises(RuntimeError, match="limite seguro"):
        namespace["_pluggy_results"]("/investments")
    assert calls == [1]


def test_sync_does_not_skip_seen_transaction_ids_before_processing_refreshed_values():
    start = SOURCE.index("for movement in inv_transactions:")
    end = SOURCE.index("UPDATE pluggy_sync_runs SET last_investment_id", start)
    movement_loop = SOURCE[start:end]
    assert "_pluggy_import_investment_transaction(item_id, investment, movement, now_text)" in movement_loop
    assert "if prior and prior['import_state'] in" not in movement_loop


def test_corrected_pluggy_buy_updates_existing_owned_operation_without_duplicate():
    con = _database()
    _add_pluggy_operation(con, quantity=10, price=20, costs=0.5)
    node = _function("_pluggy_import_investment_transaction")
    namespace = {
        "json": json,
        "math": math,
        "db": lambda: con,
        "_pluggy_date": lambda value: str(value or "")[:10],
        "_refine_pluggy_asset_type": lambda investment: "acao",
        "_pluggy_ticker": lambda investment: "PETR4",
        "_pluggy_trade_values": lambda movement: (
            float(movement.get("quantity") or 0),
            float(movement.get("value") or 0),
            float(movement.get("amount") or 0),
        ),
        "_pluggy_trade_import_reason": lambda *args: "",
        "_pluggy_expenses_total": lambda movement: float(movement.get("expenses") or 0),
        "_pluggy_reconcile_variable_manual_operation": lambda *args, **kwargs: None,
        "_PLUGGY_VARIABLE_ASSET_TYPES": {"acao"},
        "_pluggy_trade_positive_value": lambda value: abs(float(value or 0)),
        "_is_pluggy_income_movement": lambda *args: False,
        "_normalize_provento_category": lambda *args: "",
        "_pluggy_amount_candidates": lambda *args, **kwargs: [],
        "_pluggy_income_receipt_amount": lambda *args, **kwargs: 0,
        "_mark_matching_api_forecast_paid": lambda *args, **kwargs: None,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    result = namespace["_pluggy_import_investment_transaction"](
        "item-1",
        {"id": "investment-1", "code": "PETR4", "type": "EQUITY"},
        {"id": "tx-1", "type": "BUY", "tradeDate": "2026-12-05",
         "quantity": 12, "value": 22, "amount": 264, "expenses": 1.2},
        "2026-12-21T12:00:00-03:00",
    )
    assert result == "imported_operation"
    operations = con.execute(
        "SELECT id,quantidade,preco,custos,data FROM operacoes ORDER BY id"
    ).fetchall()
    assert len(operations) == 1
    assert tuple(operations[0]) == (1, 12, 22, 1.2, "2026-12-05")
    transaction = con.execute(
        "SELECT quantity,unit_value,amount,imported_operation_id,import_state "
        "FROM pluggy_investment_transactions WHERE transaction_id='tx-1'"
    ).fetchone()
    assert tuple(transaction) == (12, 22, 264, 1, "imported_operation")
    con.close()



def test_corrected_pluggy_income_updates_its_own_provento_but_keeps_same_target():
    con = _database()
    con.executescript("""
        CREATE TABLE proventos(id INTEGER PRIMARY KEY,ticker TEXT,valor_total REAL,data TEXT);
        CREATE TABLE pluggy_imported_events(
            external_id TEXT PRIMARY KEY,event_type TEXT,ticker TEXT,event_date TEXT,
            amount REAL,target_id INTEGER,import_state TEXT,created_at TEXT
        );
    """)
    con.execute("INSERT INTO proventos VALUES(10,'PETR4',10,'2026-12-04')")
    con.execute(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
            quantity,unit_value,amount,import_state,imported_operation_id,import_reason,raw_json,updated_at)
           VALUES('income-1','item-1','investment-1','PETR4','2026-12-04','Dividendo',
                  'INTEREST',0,0,10,'imported_provento',NULL,'','{}','2026-12-04T10:00:00-03:00')"""
    )
    con.execute(
        "INSERT INTO pluggy_imported_events VALUES('income-1','provento','PETR4','2026-12-04',10,10,'imported','2026-12-04')"
    )
    con.commit()
    node = _function("_pluggy_import_investment_transaction")
    namespace = {
        "json": json,
        "math": math,
        "db": lambda: con,
        "_pluggy_date": lambda value: str(value or "")[:10],
        "_refine_pluggy_asset_type": lambda investment: "acao",
        "_pluggy_ticker": lambda investment: "PETR4",
        "_pluggy_trade_values": lambda movement: (0, 0, float(movement.get("amount") or 0)),
        "_pluggy_trade_import_reason": lambda *args: "",
        "_pluggy_expenses_total": lambda movement: 0,
        "_pluggy_reconcile_variable_manual_operation": lambda *args, **kwargs: None,
        "_PLUGGY_VARIABLE_ASSET_TYPES": {"acao"},
        "_pluggy_trade_positive_value": lambda value: abs(float(value or 0)),
        "_is_pluggy_income_movement": lambda *args: True,
        "_normalize_provento_category": lambda *args: "DIVIDENDO",
        "_pluggy_amount_candidates": lambda *args, **kwargs: [12],
        "_pluggy_income_receipt_amount": lambda *args, **kwargs: 12,
        "_mark_matching_api_forecast_paid": lambda *args, **kwargs: None,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    result = namespace["_pluggy_import_investment_transaction"](
        "item-1",
        {"id": "investment-1", "code": "PETR4", "type": "EQUITY"},
        {"id": "income-1", "type": "INTEREST", "description": "Dividendos",
         "tradeDate": "2026-12-05", "amount": 12},
        "2026-12-21T12:00:00-03:00",
    )
    assert result == "imported_provento"
    assert tuple(con.execute("SELECT id,ticker,valor_total,data FROM proventos").fetchone()) == (
        10, "PETR4", 12, "2026-12-05"
    )
    assert con.execute("SELECT COUNT(*) FROM proventos").fetchone()[0] == 1
    assert tuple(con.execute(
        "SELECT target_id,amount FROM pluggy_imported_events WHERE external_id='income-1'"
    ).fetchone()) == (10, 12)
    con.close()



def test_legacy_ignored_duplicate_provento_stays_ignored_on_replay():
    con = _database()
    con.execute(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,import_state,raw_json,updated_at)
           VALUES('legacy-div-dup','provento_duplicado_ignorado','{}','2026-12-20T10:00:00-03:00')"""
    )
    con.commit()
    result = _importer(con)(
        "item-1",
        {"id": "investment-1", "code": "PETR4", "type": "EQUITY"},
        {"id": "legacy-div-dup", "type": "INTEREST", "description": "Dividendo",
         "tradeDate": "2026-12-20", "amount": 10},
        "2026-12-21T10:00:00-03:00",
    )
    assert result == "provento_duplicado_ignorado"
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0
    con.close()
