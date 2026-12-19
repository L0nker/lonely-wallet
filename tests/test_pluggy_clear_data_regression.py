"""Pluggy cleanup regression tests: provider-created data only; manual launches always survive."""
import ast
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def _function(name):
    return next(node for node in TREE.body
                if isinstance(node, ast.FunctionDef) and node.name == name)


def _database():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE pluggy_investment_transactions(
            transaction_id TEXT, item_id TEXT, import_state TEXT,
            imported_operation_id INTEGER
        );
        CREATE TABLE operacoes(id INTEGER PRIMARY KEY, detalhes TEXT);
    """)
    return con


def _helpers(con):
    names = {"_pluggy_generated_operation_ids", "_pluggy_detach_manual_operations"}
    nodes = [_function(name) for name in names]
    namespace = {"json": json, "db": lambda: con}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def test_cleanup_selects_only_provider_created_operations():
    item = "12345678-1234-1234-1234-123456789012"
    other = "87654321-1234-1234-1234-123456789012"
    con = _database()
    con.executemany(
        "INSERT INTO pluggy_investment_transactions VALUES(?,?,?,?)",
        [
            ("provider-import", item, "imported_operation", 1),
            ("manual-confirmed", item, "matched_existing", 2),
            ("manual-legacy", item, "matched_existing", 7),
            ("other-item", other, "imported_operation", 3),
        ],
    )
    con.executemany(
        "INSERT INTO operacoes(id,detalhes) VALUES(?,?)",
        [
            (1, json.dumps({"origem": "Pluggy", "item_id": item})),
            (2, json.dumps({"origem": "Pluggy", "item_id": item,
                            "pluggy_transaction_id": "manual-confirmed",
                            "confirmacao_lancamento_manual": True})),
            (3, json.dumps({"origem": "Pluggy", "item_id": other})),
            (4, json.dumps({"origem": "Manual", "descricao": "manual independente"})),
            (5, json.dumps({"pluggy_snapshot": "PluggySnapshot:" + item})),
            (6, json.dumps({"origem": "Pluggy", "item_id": item,
                            "confirmacao_lancamento_manual": True,
                            "pluggy_transaction_part": "quantidade_faltante"})),
            (7, json.dumps({"origem": "Pluggy", "item_id": item,
                            "descricao": "linha manual antiga conciliada"})),
        ],
    )
    helpers = _helpers(con)
    assert helpers["_pluggy_generated_operation_ids"](item, con) == [1, 5, 6]


def test_manual_operation_confirmed_by_pluggy_is_detached_and_preserved():
    item = "12345678-1234-1234-1234-123456789012"
    con = _database()
    con.execute(
        "INSERT INTO pluggy_investment_transactions VALUES(?,?,?,?)",
        ("manual-confirmed", item, "matched_existing", 22),
    )
    original = {
        "origem": "Pluggy", "item_id": item,
        "pluggy_transaction_id": "manual-confirmed",
        "confirmacao_lancamento_manual": True,
        "data_confirmacao": "2026-12-19",
        "descricao": "Compra digitada manualmente",
        "valor_bruto": 250.00,
    }
    con.execute("INSERT INTO operacoes VALUES(?,?)", (22, json.dumps(original)))
    helpers = _helpers(con)
    assert helpers["_pluggy_detach_manual_operations"](item, con) == 1
    details = json.loads(con.execute(
        "SELECT detalhes FROM operacoes WHERE id=22"
    ).fetchone()["detalhes"])
    assert details["origem"] == "Manual"
    assert details["descricao"] == "Compra digitada manualmente"
    assert details["valor_bruto"] == 250.00
    assert "item_id" not in details
    assert "pluggy_transaction_id" not in details
    assert helpers["_pluggy_generated_operation_ids"](item, con) == []


def test_partial_manual_match_keeps_manual_quantity_and_deletes_only_pluggy_remainder():
    item = "12345678-1234-1234-1234-123456789012"
    con = _database()
    con.executemany(
        "INSERT INTO operacoes VALUES(?,?)",
        [
            (30, json.dumps({
                "origem": "Pluggy", "item_id": item,
                "confirmacao_lancamento_manual": True,
                "pluggy_transaction_id": "tx-30", "quantidade": 5,
            })),
            (31, json.dumps({
                "origem": "Pluggy", "item_id": item,
                "confirmacao_lancamento_manual": True,
                "pluggy_transaction_part": "quantidade_faltante",
                "pluggy_transaction_id": "tx-30", "quantidade": 3,
            })),
        ],
    )
    helpers = _helpers(con)
    assert helpers["_pluggy_detach_manual_operations"](item, con) == 1
    assert helpers["_pluggy_generated_operation_ids"](item, con) == [31]
    manual = json.loads(con.execute(
        "SELECT detalhes FROM operacoes WHERE id=30"
    ).fetchone()["detalhes"])
    assert manual["origem"] == "Manual"
    assert manual["quantidade"] == 5
    assert "item_id" not in manual


def test_legacy_provider_import_is_found_by_transaction_foreign_key():
    item = "12345678-1234-1234-1234-123456789012"
    con = _database()
    con.execute(
        "INSERT INTO pluggy_investment_transactions VALUES(?,?,?,?)",
        ("legacy", item, "imported_operation", 77),
    )
    con.execute("INSERT INTO operacoes VALUES(?,?)", (77, json.dumps({"old": True})))
    assert _helpers(con)["_pluggy_generated_operation_ids"](item, con) == [77]


def test_clear_route_preserves_manual_operations_and_rebuilds_dashboard():
    start = MAIN.index("def pluggy_clear_item_data(item_id):")
    end = MAIN.index("@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])", start)
    route = MAIN[start:end]
    assert "_pluggy_generated_operation_ids(item_id,con)" in route
    assert "_pluggy_detach_manual_operations(item_id,con)" in route
    assert "lancamentos_manuais_preservados" in route
    assert "dashboard_keys" in route
    assert "dashboard_refreshed" in route
    assert "_run_background_cache_refresh_task(('dashboard',None))" in route


def test_cleanup_confirmation_promises_all_manual_launches_are_preserved():
    assert "Todos os lançamentos manuais serão preservados" in (
        ROOT / "app" / "templates" / "index.html"
    ).read_text(encoding="utf-8")
