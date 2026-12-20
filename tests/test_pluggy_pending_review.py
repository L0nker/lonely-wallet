"""Tests for persistent review of incomplete Pluggy movements and aligned launches UI."""
import ast
import json
import math
import re
import sqlite3
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, jsonify

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)


def _nodes(*names):
    wanted = set(names)
    return [
        node for node in TREE.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in wanted
    ]


def _namespace_for_migration():
    namespace = {}
    exec(compile(ast.Module(body=_nodes("_ensure_pluggy_investment_transaction_columns"), type_ignores=[]),
                 "app/main.py", "exec"), namespace)
    return namespace


def _database(with_reviewed=True):
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    reviewed = ", reviewed_at TEXT NOT NULL DEFAULT ''" if with_reviewed else ""
    con.executescript(f"""
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY,item_id TEXT NOT NULL,investment_id TEXT NOT NULL,
            ticker TEXT NOT NULL DEFAULT '',transaction_date TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',movement_type TEXT NOT NULL DEFAULT '',
            quantity REAL NOT NULL DEFAULT 0,unit_value REAL NOT NULL DEFAULT 0,
            amount REAL NOT NULL DEFAULT 0,import_state TEXT NOT NULL DEFAULT 'imported_only',
            imported_operation_id INTEGER,import_reason TEXT NOT NULL DEFAULT ''{reviewed},
            raw_json TEXT NOT NULL DEFAULT '{{}}',updated_at TEXT NOT NULL
        );
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,ticker TEXT,tipo TEXT,lado TEXT,
            quantidade REAL,preco REAL,data TEXT,custos REAL,status TEXT,
            data_registro TEXT,data_execucao TEXT,detalhes TEXT
        );
        CREATE TABLE pluggy_imported_events(
            external_id TEXT PRIMARY KEY,event_type TEXT,ticker TEXT,event_date TEXT,
            amount REAL,target_id INTEGER,import_state TEXT,created_at TEXT
        );
    """)
    return con


def _trade_namespace(con):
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


def _pending_namespace(con):
    names = (
        "pluggy_movimentacoes_pendentes", "_pluggy_trade_positive_value",
        "_pluggy_trade_values", "_pluggy_trade_import_reason",
    )
    namespace = {"json": json, "db": lambda: con, "math": math}
    exec(compile(ast.Module(body=_nodes(*names), type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def test_reviewed_at_migration_adds_column_to_old_database_and_is_idempotent():
    con = _database(with_reviewed=False)
    con.execute("ALTER TABLE pluggy_investment_transactions DROP COLUMN import_reason")
    migrate = _namespace_for_migration()["_ensure_pluggy_investment_transaction_columns"]
    migrate(con)
    migrate(con)
    columns = {row["name"] for row in con.execute(
        "PRAGMA table_info(pluggy_investment_transactions)"
    )}
    assert "import_reason" in columns
    assert "reviewed_at" in columns
    con.execute(
        "INSERT INTO pluggy_investment_transactions(transaction_id,item_id,investment_id,updated_at) "
        "VALUES('tx-old','item-1','investment-1','2026-12-19')"
    )
    assert con.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='tx-old'"
    ).fetchone()["reviewed_at"] == ""
    con.close()


def test_endpoint_marks_only_imported_only_and_is_idempotent():
    con = _database()
    con.execute(
        "INSERT INTO pluggy_investment_transactions(transaction_id,item_id,investment_id,ticker,"
        "quantity,unit_value,amount,import_state,updated_at) "
        "VALUES('tx-review','item-1','inv-1','ITSA4',8,12.68,101.44,'imported_only','2026-12-19')"
    )
    con.commit()
    endpoint_node = next(node for node in TREE.body
                         if isinstance(node, ast.FunctionDef) and node.name == "pluggy_resolve_pending_movement")
    active_wallet = ContextVar("pending_review_wallet", default="user-a:wallet-a")
    databases = {"user-a:wallet-a": con}
    flask_app = Flask(__name__)
    namespace = {
        "app": flask_app,
        "db": lambda: databases[active_wallet.get()],
        "datetime": datetime,
        "TZ": ZoneInfo("America/Sao_Paulo"),
        "jsonify": jsonify,
    }
    exec(compile(ast.Module(body=[endpoint_node], type_ignores=[]), "app/main.py", "exec"), namespace)
    endpoint = namespace["pluggy_resolve_pending_movement"]
    def call(transaction_id):
        with flask_app.test_request_context("/api/pluggy/pending/" + transaction_id + "/resolve", method="POST"):
            result = endpoint(transaction_id)
        response, status = result if isinstance(result, tuple) else (result, 200)
        return response.get_json(), status

    body, status = call("tx-review")
    assert status == 200 and body == {"ok": True}
    first_timestamp = con.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='tx-review'"
    ).fetchone()["reviewed_at"]
    parsed = datetime.fromisoformat(first_timestamp)
    assert parsed.utcoffset().total_seconds() == -3 * 3600

    body, status = call("tx-review")
    assert status == 200 and body == {"ok": True}
    assert con.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='tx-review'"
    ).fetchone()["reviewed_at"] == first_timestamp
    untouched = con.execute(
        "SELECT import_state,quantity,unit_value,amount FROM pluggy_investment_transactions "
        "WHERE transaction_id='tx-review'"
    ).fetchone()
    assert tuple(untouched) == ("imported_only", 8, 12.68, 101.44)

    body, status = call("missing-id")
    assert status == 404 and body["ok"] is False and body.get("error")
    con.execute(
        "INSERT INTO pluggy_investment_transactions(transaction_id,item_id,investment_id,import_state,updated_at) "
        "VALUES('tx-imported','item-1','inv-2','imported_operation','2026-12-19')"
    )
    con.commit()
    body, status = call("tx-imported")
    assert status == 409 and body["ok"] is False and body.get("error")
    assert con.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='tx-imported'"
    ).fetchone()["reviewed_at"] == ""
    con.close()


def test_endpoint_uses_the_active_wallet_database_and_does_not_cross_wallets():
    first = _database()
    second = _database()
    for con in (first, second):
        con.execute(
            "INSERT INTO pluggy_investment_transactions(transaction_id,item_id,investment_id,import_state,updated_at) "
            "VALUES('same-external-id','item-1','inv-1','imported_only','2026-12-19')"
        )
        con.commit()
    active_wallet = ContextVar("pending_review_isolation", default="user-a:wallet-a")
    databases = {"user-a:wallet-a": first, "user-b:wallet-b": second}
    endpoint_node = next(node for node in TREE.body
                         if isinstance(node, ast.FunctionDef) and node.name == "pluggy_resolve_pending_movement")
    flask_app = Flask(__name__)
    namespace = {
        "app": flask_app,
        "db": lambda: databases[active_wallet.get()],
        "datetime": datetime,
        "TZ": ZoneInfo("America/Sao_Paulo"),
        "jsonify": jsonify,
    }
    exec(compile(ast.Module(body=[endpoint_node], type_ignores=[]), "app/main.py", "exec"), namespace)
    endpoint = namespace["pluggy_resolve_pending_movement"]
    with flask_app.test_request_context("/api/pluggy/pending/same-external-id/resolve", method="POST"):
        response = endpoint("same-external-id")
    assert response.get_json() == {"ok": True}
    assert first.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='same-external-id'"
    ).fetchone()["reviewed_at"]
    assert second.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='same-external-id'"
    ).fetchone()["reviewed_at"] == ""
    first.close()
    second.close()


def test_global_request_guard_authenticates_and_checks_origin_for_post_endpoints():
    assert "@app.before_request\ndef require_user_authentication():" in SOURCE
    guard_start = SOURCE.index("def require_user_authentication():")
    guard = SOURCE[guard_start:guard_start + 1100]
    assert "request.method in ('POST', 'PUT', 'PATCH', 'DELETE')" in guard
    assert "not _origin_is_same_host()" in guard
    assert "authenticated = bool(session.get('authenticated') and user_id)" in SOURCE
    route_start = SOURCE.index("@app.route('/api/pluggy/pending/<transaction_id>/resolve', methods=['POST'])")
    route = SOURCE[route_start:route_start + 1600]
    assert "con = db()" in route
    assert "import_state" in route
    assert "reviewed_at" in route


def test_pending_list_hides_reviewed_rows_and_preserves_other_incomplete_rows():
    con = _database()
    con.executemany(
        "INSERT INTO pluggy_investment_transactions(transaction_id,item_id,investment_id,ticker,"
        "transaction_date,movement_type,quantity,unit_value,amount,import_state,import_reason,reviewed_at,raw_json,updated_at) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        [
            ("pending-a","item-1","inv-1","ITSA4","2026-12-04","BUY",8,0,0,"imported_only",
             "Preço unitário ausente", "", "{}", "2026-12-19"),
            ("reviewed-b","item-1","inv-2","BBSE3","2026-12-05","BUY",5,0,0,"imported_only",
             "Preço unitário ausente", "2026-12-19T22:00:00-03:00", "{}", "2026-12-19"),
            ("imported-c","item-1","inv-3","BBDC4","2026-12-06","BUY",1,1,1,"imported_operation",
             "", "", "{}", "2026-12-19"),
            ("removed-d","item-1","inv-4","ITUB4","2026-12-07","BUY",2,10,20,"removed_by_user",
             "Lançamento removido pelo usuário", "", "{}", "2026-12-19"),
        ],
    )
    con.commit()
    pending = _pending_namespace(con)["pluggy_movimentacoes_pendentes"](con)
    assert [row["transaction_id"] for row in pending] == ["pending-a"]
    assert pending[0]["motivo"] == "Preço unitário ausente"
    con.close()


def test_reimport_of_incomplete_movement_keeps_review_marker_and_later_complete_import_works():
    con = _database()
    importer = _trade_namespace(con)
    investment = {"id": "investment-1", "code": "ITSA4", "type": "EQUITY", "subtype": "STOCK"}
    movement = {"id": "tx-repeat", "type": "BUY", "tradeDate": "2026-12-04",
                "quantity": 8, "value": None, "amount": None}
    result = importer["_pluggy_import_investment_transaction"](
        "item-1", investment, movement, "2026-12-19T22:00:00-03:00"
    )
    assert result == "imported_only"
    con.execute(
        "UPDATE pluggy_investment_transactions SET reviewed_at=? WHERE transaction_id=?",
        ("2026-12-19T22:01:00-03:00", "tx-repeat")
    )
    con.commit()
    result = importer["_pluggy_import_investment_transaction"](
        "item-1", investment, movement, "2026-12-19T22:02:00-03:00"
    )
    assert result == "imported_only"
    assert con.execute(
        "SELECT reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='tx-repeat'"
    ).fetchone()["reviewed_at"] == "2026-12-19T22:01:00-03:00"

    movement["value"] = 12.68
    result = importer["_pluggy_import_investment_transaction"](
        "item-1", investment, movement, "2026-12-19T22:03:00-03:00"
    )
    assert result == "imported_operation"
    row = con.execute(
        "SELECT import_state,reviewed_at FROM pluggy_investment_transactions WHERE transaction_id='tx-repeat'"
    ).fetchone()
    assert row["import_state"] == "imported_operation"
    assert row["reviewed_at"] == "2026-12-19T22:01:00-03:00"
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 1
    con.close()


def test_operation_table_has_exact_headers_in_order_and_left_alignment():
    start = HTML.index("function renderOperationsByType(allOps){")
    end = HTML.index("\nfunction renderImportedBalances", start)
    renderer = HTML[start:end]
    header = re.search(r'<thead><tr>(.*?)</tr></thead>', renderer, flags=re.S)
    assert header
    labels = re.findall(r"<th>(.*?)</th>", header.group(1), flags=re.S)
    assert labels == ["Data", "Ativo", "Operação", "Quantidade", "Preço unitário", "Total", "Status", ""]
    style_start = HTML.index('<style id="v7-0-45-operation-left-align-and-pluggy-pending-review">')
    style_end = HTML.index("</style>", style_start)
    alignment_css = HTML[style_start:style_end]
    assert "text-align: left !important" in alignment_css
    assert not re.search(r"text-align\s*:\s*(?:right|center)", alignment_css, flags=re.I)
    assert not re.search(r"justify-content\s*:\s*(?:flex-end|center)", alignment_css, flags=re.I)


def test_pending_section_header_is_stacked_and_three_column_grid_is_responsive():
    section_start = HTML.index('<section class="pluggy-manager-section pluggy-pending-section">')
    section_end = HTML.index("</section>", section_start)
    section = HTML[section_start:section_end]
    assert 'class="pluggy-pending-copy"' in section
    assert section.index("Movimentações pendentes") < section.index(
        "Movimentos incompletos não entram na carteira nem em Lançamentos."
    ) < section.index('id="pluggyMovimentacoesPendentes"')
    style_start = HTML.index('<style id="v7-0-45-operation-left-align-and-pluggy-pending-review">')
    style_end = HTML.index("</style>", style_start)
    css = HTML[style_start:style_end]
    assert "grid-template-columns: repeat(3,minmax(0,1fr))" in css
    assert "grid-template-columns: repeat(2,minmax(0,1fr))" in css
    assert "grid-template-columns: minmax(0,1fr)" in css
    assert "overflow-wrap: anywhere" in css


def test_pending_renderer_escapes_dynamic_fields_and_includes_review_action():
    start = HTML.index("function pluggyMovimentacoesPendentes(rows){")
    end = HTML.index("\nasync function loadPluggyState(){", start)
    renderer = HTML[start:end]
    assert "escapeHTML(row.ticker" in renderer
    assert "escapeHTML(row.motivo" in renderer
    assert "escapeHTML(transactionId)" in renderer
    assert "onclick=\"markPluggyPendingResolved(this.dataset.transactionId,this)\"" in renderer
    assert ">Já corrigi</button>" in renderer
    assert "Nenhuma movimentação pendente de importação." in renderer


def test_review_route_does_not_modify_the_import_upsert_fields():
    start = SOURCE.index("def _pluggy_import_investment_transaction(")
    end = SOURCE.index("\n\ndef _pluggy_clear_fixed_income_imports(", start)
    importer = SOURCE[start:end]
    assert "reviewed_at" not in importer
    assert "import_state=CASE" in importer
