"""Regression tests for Pluggy Item duplicate registration protection."""
import ast
import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


def _load_helpers(connection):
    tree = ast.parse(MAIN)
    names = {"_pluggy_orphaned_generated_operation_ids", "_pluggy_generated_operation_ids", "_pluggy_item_imported_data_count", "_pluggy_item_registration_error"}
    nodes = [
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name in names
    ]
    namespace = {"json": json, "db": lambda: connection}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app/main.py", "exec"), namespace)
    return namespace


def _database():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE pluggy_items(item_id TEXT PRIMARY KEY, active INTEGER NOT NULL DEFAULT 1);
        CREATE TABLE pluggy_investments(item_id TEXT, investment_id TEXT);
        CREATE TABLE pluggy_investment_transactions(transaction_id TEXT, item_id TEXT, import_state TEXT NOT NULL DEFAULT 'imported_only', imported_operation_id INTEGER);
        CREATE TABLE pluggy_position_snapshots(item_id TEXT);
        CREATE TABLE pluggy_transactions(item_id TEXT);
        CREATE TABLE pluggy_accounts(item_id TEXT);
        CREATE TABLE pluggy_imported_events(external_id TEXT, event_type TEXT, target_id INTEGER);
        CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY);
        CREATE TABLE operacoes(id INTEGER PRIMARY KEY, detalhes TEXT);
    """)
    return con


class PluggyDuplicateItemGuardTests(unittest.TestCase):
    def test_active_item_cannot_be_registered_twice(self):
        con = _database()
        con.execute("INSERT INTO pluggy_items(item_id,active) VALUES('12345678-1234-1234-1234-123456789012',1)")
        helpers = _load_helpers(con)
        message = helpers["_pluggy_item_registration_error"]("12345678-1234-1234-1234-123456789012", con)
        self.assertIn("já está cadastrado", message)
        self.assertEqual(
            helpers["_pluggy_item_imported_data_count"]("12345678-1234-1234-1234-123456789012", con),
            0
        )

    def test_disconnected_item_with_any_saved_import_blocks_re_registration(self):
        item_id = "12345678-1234-1234-1234-123456789012"
        con = _database()
        con.execute("INSERT INTO pluggy_items(item_id,active) VALUES(?,0)", (item_id,))
        con.execute("INSERT INTO pluggy_investments VALUES(?,?)", (item_id, "investment-1"))
        con.execute("INSERT INTO pluggy_investment_transactions(transaction_id,item_id) VALUES(?,?)", ("transaction-1", item_id))
        con.execute("INSERT INTO pluggy_position_snapshots VALUES(?)", (item_id,))
        con.execute("INSERT INTO pluggy_transactions VALUES(?)", (item_id,))
        con.execute("INSERT INTO pluggy_accounts VALUES(?)", (item_id,))
        con.execute("INSERT INTO pluggy_imported_events VALUES(?,?,?)", ("transaction-1", "provento", 7))
        con.execute("INSERT INTO wallet_snapshot_cache VALUES(?)", ("pluggy:item:" + item_id,))
        con.execute("INSERT INTO wallet_snapshot_cache VALUES(?)", ("pluggy:investments:" + item_id,))
        con.execute("INSERT INTO wallet_snapshot_cache VALUES(?)", ("pluggy:investment-transactions:investment-1",))
        con.execute("INSERT INTO operacoes VALUES(?,?)", (1, json.dumps({"origem":"Pluggy","item_id":item_id})))
        helpers = _load_helpers(con)
        self.assertGreater(
            helpers["_pluggy_item_imported_data_count"](item_id, con), 0
        )
        message = helpers["_pluggy_item_registration_error"](item_id, con)
        self.assertIn("dados de importações salvos", message)
        self.assertIn("exclua os dados importados", message)

    def test_cleared_disconnected_item_can_be_registered_again(self):
        item_id = "12345678-1234-1234-1234-123456789012"
        con = _database()
        con.execute("INSERT INTO pluggy_items(item_id,active) VALUES(?,0)", (item_id,))
        helpers = _load_helpers(con)
        self.assertEqual(helpers["_pluggy_item_registration_error"](item_id, con), "")
        con.execute("INSERT INTO pluggy_position_snapshots VALUES(?)", (item_id,))
        self.assertNotEqual(helpers["_pluggy_item_registration_error"](item_id, con), "")
        con.execute("DELETE FROM pluggy_position_snapshots WHERE item_id=?", (item_id,))
        self.assertEqual(helpers["_pluggy_item_registration_error"](item_id, con), "")

    def test_route_checks_before_external_validation_and_rechecks_atomically(self):
        start = MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])")
        end = MAIN.index("@app.route('/api/pluggy/items/<item_id>/clear'", start)
        route = MAIN[start:end]
        self.assertLess(
            route.index("_pluggy_item_registration_error(item_id)"),
            route.index("con.execute('BEGIN IMMEDIATE')")
        )
        self.assertIn("con.execute('BEGIN IMMEDIATE')", route)
        self.assertIn("_pluggy_item_registration_error(item_id, con)", route)
        self.assertIn("VALUES(?,?,?,?,?,0,'',?,?)", route)
        self.assertIn("active=0", route)
        self.assertIn("sync_started=False", route)
        self.assertNotIn("_pluggy_request(", route)
        self.assertNotIn("_start_pluggy_item_sync_after_add(", route)



if __name__ == "__main__":
    unittest.main()
