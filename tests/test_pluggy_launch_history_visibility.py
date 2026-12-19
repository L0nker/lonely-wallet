"""Regression tests for Pluggy positions and movements visible from the Launches page."""
from __future__ import annotations

import ast
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_pluggy_trade_date_preserves_iso_calendar_day_instead_of_shifting_to_previous_timezone_day():
    tree = ast.parse(MAIN)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "_pluggy_date"
    )
    namespace = {
        "date": date,
        "datetime": datetime,
        "TZ": ZoneInfo("America/Sao_Paulo"),
    }
    exec(
        compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"),
        namespace,
    )
    parse_date = namespace["_pluggy_date"]
    assert parse_date("2026-12-04T00:00:00.000Z") == "2026-12-04"
    assert parse_date("2026-12-04") == "2026-12-04"
    assert parse_date("2026-12-04T00:00:00-03:00") == "2026-12-04"
    assert parse_date("") == ""


def _load_helper(connection):
    tree = ast.parse(MAIN)
    nodes = [
        item for item in tree.body
        if isinstance(item, ast.FunctionDef)
        and item.name in {"_pluggy_launch_page_data", "_pluggy_operation_side"}
    ]
    namespace = {
        "db": lambda: connection,
        "json": json,
        "_pluggy_asset_type": lambda investment: str(investment.get("type") or "outros").lower(),
    }
    exec(
        compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"),
        namespace,
    )
    return namespace["_pluggy_launch_page_data"]


def _connection():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE pluggy_items(
            item_id TEXT PRIMARY KEY, active INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE pluggy_investments(
            item_id TEXT, investment_id TEXT, name TEXT DEFAULT '', code TEXT DEFAULT '',
            raw_json TEXT DEFAULT '{}'
        );
        CREATE TABLE pluggy_position_snapshots(
            item_id TEXT, investment_id TEXT, ticker TEXT, asset_type TEXT,
            quantity REAL, amount_original REAL, balance REAL, snapshot_at TEXT,
            baseline_at TEXT DEFAULT ''
        );
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT PRIMARY KEY, item_id TEXT, investment_id TEXT,
            ticker TEXT, transaction_date TEXT, description TEXT, movement_type TEXT,
            quantity REAL, unit_value REAL, amount REAL, import_state TEXT,
            imported_operation_id INTEGER, raw_json TEXT, updated_at TEXT
        );
        CREATE TABLE operacoes(
            id INTEGER PRIMARY KEY, ticker TEXT, tipo TEXT, lado TEXT, quantidade REAL,
            preco REAL, data TEXT, custos REAL, status TEXT, data_registro TEXT,
            data_execucao TEXT, detalhes TEXT
        );
    """)
    con.executemany(
        "INSERT INTO pluggy_items(item_id,active) VALUES(?,?)",
        [("active-item", 1), ("inactive-item", 0)],
    )
    return con


def test_snapshot_only_positions_are_exposed_but_real_ledger_positions_are_not_duplicated():
    con = _connection()
    con.executemany(
        """INSERT INTO pluggy_position_snapshots
           (item_id,investment_id,ticker,asset_type,quantity,amount_original,balance,snapshot_at,baseline_at)
           VALUES(?,?,?,?,?,?,?,?,?)""",
        [
            ("active-item", "cpts-1", "CPTS11", "fii", 10, 1000, 1100, "2026-12-19T10:00:00-03:00", "2026-12-01"),
            ("active-item", "cpts-2", "CPTS11", "fii", 5, 500, 550, "2026-12-19T10:00:00-03:00", "2026-12-01"),
            ("active-item", "petr", "PETR4", "acao", 2, 60, 80, "2026-12-19T10:00:00-03:00", "2026-12-01"),
            ("inactive-item", "kncr", "KNCR11", "fii", 3, 300, 330, "2026-12-19T10:00:00-03:00", "2026-12-01"),
        ],
    )
    con.execute(
        """INSERT INTO pluggy_investments(item_id,investment_id,name,code,raw_json)
           VALUES('active-item','cpts-1','Capitânia Securities II','CPTS11','{}')"""
    )
    con.execute(
        """INSERT INTO operacoes
           (id,ticker,tipo,lado,quantidade,preco,data,custos,status,data_registro,data_execucao,detalhes)
           VALUES(1,'PETR4','acao','compra',2,30,'2026-12-01',0,'executada','','','{}')"""
    )
    con.commit()

    payload = _load_helper(con)()

    assert len(payload["pluggy_posicoes_sem_historico"]) == 1
    row = payload["pluggy_posicoes_sem_historico"][0]
    assert row["ticker"] == "CPTS11"
    assert row["tipo"] == "fii"
    assert row["quantidade"] == 15
    assert row["capital_original"] == 1500
    assert row["saldo_atual"] == 1650
    assert row["nome"] == "Capitânia Securities II"
    assert row["somente_leitura"] is True
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 1


def test_only_unconverted_buy_sell_and_transfer_movements_are_exposed_as_pending_read_only_rows():
    con = _connection()
    con.executemany(
        """INSERT INTO pluggy_investments(item_id,investment_id,name,code,raw_json)
           VALUES(?,?,?,?,?)""",
        [
            ("active-item", "inv-1", "CPTS11", "CPTS11", '{"type":"fii"}'),
            ("active-item", "inv-2", "PETR4", "PETR4", '{"type":"acao"}'),
        ],
    )
    con.executemany(
        """INSERT INTO pluggy_investment_transactions
           (transaction_id,item_id,investment_id,ticker,transaction_date,description,movement_type,
            quantity,unit_value,amount,import_state,imported_operation_id,raw_json,updated_at)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        [
            ("pending-buy", "active-item", "inv-1", "CPTS11", "2026-12-10", "Compra", "BUY",
             5, 0, 250, "imported_only", None, '{"type":"BUY"}', "2026-12-19"),
            ("pending-sell", "active-item", "inv-2", "PETR4", "", "Venda sem data", "SELL",
             0, 40, 0, "imported_only", None, '{"type":"SELL"}', "2026-12-19"),
            ("income", "active-item", "inv-1", "CPTS11", "2026-12-10", "Dividendo", "DIVIDEND",
             0, 0, 12, "imported_only", None, '{"type":"DIVIDEND"}', "2026-12-19"),
            ("already-linked", "active-item", "inv-2", "PETR4", "2026-12-11", "Compra", "BUY",
             1, 40, 40, "imported_only", 99, '{"type":"BUY"}', "2026-12-19"),
            ("inactive", "inactive-item", "inv-3", "KNCR11", "2026-12-10", "Compra", "BUY",
             1, 100, 100, "imported_only", None, '{"type":"BUY"}', "2026-12-19"),
            ("transfer-in", "active-item", "inv-1", "PCIP11", "2026-12-04", "Conversão recebida", "TRANSFER",
             12, 71.62, 859.44, "imported_only", None, '{"type":"TRANSFER","movementType":"CREDIT"}', "2026-12-19"),
            ("transfer-out", "active-item", "inv-2", "RBRR11", "2026-12-04", "Conversão enviada", "TRANSFER",
             13, 69.81, 907.53, "imported_only", None, '{"type":"TRANSFER","movementType":"DEBIT"}', "2026-12-19"),
        ],
    )
    con.commit()

    payload = _load_helper(con)()
    rows = payload["pluggy_movimentacoes_pendentes"]

    assert {row["transaction_id"] for row in rows} == {
        "pending-buy", "pending-sell", "transfer-in", "transfer-out"
    }
    buy = next(row for row in rows if row["transaction_id"] == "pending-buy")
    assert buy["lado"] == "compra"
    assert buy["tipo"] == "fii"
    assert buy["preco"] == 50
    assert buy["valor_total"] == 250
    assert "Movimentação recebida" in buy["pendencia"]
    sell = next(row for row in rows if row["transaction_id"] == "pending-sell")
    assert sell["lado"] == "venda"
    assert "data ausente" in sell["pendencia"]
    assert "quantidade ausente" in sell["pendencia"]
    transfer_in = next(row for row in rows if row["transaction_id"] == "transfer-in")
    assert transfer_in["lado"] == "compra"
    assert transfer_in["movimento"] == "TRANSFER"
    assert transfer_in["ticker"] == "PCIP11"
    assert transfer_in["quantidade"] == 12
    assert transfer_in["preco"] == 71.62
    transfer_out = next(row for row in rows if row["transaction_id"] == "transfer-out")
    assert transfer_out["lado"] == "venda"
    assert transfer_out["movimento"] == "TRANSFER"
    assert transfer_out["ticker"] == "RBRR11"
    assert transfer_out["quantidade"] == 13
    assert transfer_out["preco"] == 69.81
    assert all(row["somente_leitura"] is True for row in rows)
    assert con.execute("SELECT COUNT(*) FROM operacoes").fetchone()[0] == 0


def test_pluggy_transfer_direction_maps_credit_to_acquisition_and_debit_to_disposal():
    tree = ast.parse(MAIN)
    node = next(
        item for item in tree.body
        if isinstance(item, ast.FunctionDef) and item.name == "_pluggy_operation_side"
    )
    namespace = {}
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    side = namespace["_pluggy_operation_side"]
    assert side({"type": "BUY"}) == "compra"
    assert side({"type": "SELL"}) == "venda"
    assert side({"type": "TRANSFER", "movementType": "CREDIT"}) == "compra"
    assert side({"type": "TRANSFER", "movementType": "DEBIT"}) == "venda"
    assert side({"type": "TRANSFER"}) == "venda"  # Pluggy default for non-BUY movements.
    assert side({"type": "TAX", "movementType": "DEBIT"}) == ""


def test_transfers_are_imported_as_operations_and_not_as_income():
    importer_start = MAIN.index("def _pluggy_import_investment_transaction(")
    importer_end = MAIN.index("\n\ndef ", importer_start + 1)
    importer = MAIN[importer_start:importer_end]
    assert "operation_side = _pluggy_operation_side(movement)" in importer
    assert "if operation_side and ticker and trade_date and qty > 0:" in importer
    assert "'pluggy_movement_type':movement_type" in importer
    assert "'pluggy_movement_direction':str(movement.get('movementType') or '').upper()" in importer
    assert "'conversao':movement_type == 'TRANSFER'" in importer
    assert "movement_type not in ('BUY', 'SELL', 'TAX', 'TRANSFER', 'AMORTIZATION')" in importer


def test_launches_page_renders_pluggy_supplement_separately_from_real_operations():
    assert 'id="pluggyLaunchSupplement"' in HTML
    assert 'id="pluggyPositionsWithoutHistory"' in HTML
    assert 'id="pluggyPendingMovements"' in HTML
    start = HTML.index("function renderPluggyLaunchSupplement(){")
    end = HTML.index("function getTopPaidDividendPayers(", start)
    renderer = HTML[start:end]
    assert "state.pluggy_posicoes_sem_historico" in renderer
    assert "state.pluggy_movimentacoes_pendentes" in renderer
    assert "Pluggy · posição atual" in renderer
    assert "somente compras e vendas executadas e registradas em Lançamentos alteram a quantidade" in HTML
    assert "movimentações pendentes não somam nem subtraem cotas por conta própria" in HTML
    assert "Conversão recebida" in renderer
    assert "Conversão enviada" in renderer
    assert "const operationLabel=metadata.conversao" in HTML
    assert "movement_type,'')) IN ('BUY','SELL','TRANSFER')" in MAIN
    assert "Somente leitura" in renderer
    assert "Capital original informado" in renderer
    assert "renderPluggyLaunchSupplement();" in HTML
    assert "renderOperationsByType(allOps);" in HTML


def test_dashboard_attaches_pluggy_launch_data_for_cached_and_fresh_responses():
    start = MAIN.index("@app.route('/api/dashboard')")
    end = MAIN.index("\n# Consulta de renda variável", start)
    route = MAIN[start:end]
    assert route.count("update(_pluggy_launch_page_data())") == 2
    assert "return jsonify(cached_payload)" in route
    assert "return jsonify(response_payload)" in route
