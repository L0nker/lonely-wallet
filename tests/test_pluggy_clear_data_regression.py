"""Pluggy cleanup regression tests, including manual rows confirmed by an Item."""
import ast
import json
import sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
MAIN=(ROOT/"app"/"main.py").read_text(encoding="utf-8")
TREE=ast.parse(MAIN)
def _function(name):
    return next(n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name==name)
def _db():
    con=sqlite3.connect(":memory:"); con.row_factory=sqlite3.Row
    con.executescript("""CREATE TABLE pluggy_investment_transactions(transaction_id TEXT,item_id TEXT,import_state TEXT,imported_operation_id INTEGER);
    CREATE TABLE operacoes(id INTEGER PRIMARY KEY,detalhes TEXT);""")
    return con
def _helper(con):
    node=_function("_pluggy_generated_operation_ids")
    ns={"json":json,"db":lambda:con}
    exec(compile(ast.Module(body=[node],type_ignores=[]),"app/main.py","exec"),ns)
    return ns[node.name]
def test_cleanup_removes_provider_import_and_manual_operation_confirmed_by_item():
    item="12345678-1234-1234-1234-123456789012"; other="87654321-1234-1234-1234-123456789012"; con=_db()
    con.executemany("INSERT INTO pluggy_investment_transactions VALUES(?,?,?,?)",[
        ("provider",item,"imported_operation",1),("manual-confirmed",item,"matched_existing",2),
        ("other-item",other,"imported_operation",3)])
    con.executemany("INSERT INTO operacoes(id,detalhes) VALUES(?,?)",[
        (1,json.dumps({"origem":"Pluggy","item_id":item})),
        (2,json.dumps({"origem":"Pluggy","item_id":item,"pluggy_transaction_id":"manual-confirmed","confirmacao_lancamento_manual":True})),
        (3,json.dumps({"origem":"Pluggy","item_id":other})),
        (4,json.dumps({"origem":"Manual","descricao":"manual independente"})),
        (5,json.dumps({"pluggy_snapshot":"PluggySnapshot:"+item}))])
    assert _helper(con)(item,con)==[1,2,5]
def test_legacy_imported_operation_found_by_transaction_fk_without_json_marker():
    item="12345678-1234-1234-1234-123456789012"; con=_db()
    con.execute("INSERT INTO pluggy_investment_transactions VALUES(?,?,?,?)",("legacy",item,"imported_operation",77))
    con.execute("INSERT INTO operacoes VALUES(?,?)",(77,json.dumps({"old":True})))
    assert _helper(con)(item,con)==[77]
def test_clear_route_invalidates_dashboard_and_rebuilds_it():
    start=MAIN.index("def pluggy_clear_item_data(item_id):")
    end=MAIN.index("@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])",start)
    route=MAIN[start:end]
    assert "_pluggy_generated_operation_ids(item_id,con)" in route
    assert "transaction_import_state']!='matched_existing'" in route
    assert "dashboard_keys" in route
    assert "dashboard_refreshed" in route
    assert "_run_background_cache_refresh_task(('dashboard',None))" in route
def test_cleanup_state_count_includes_pluggy_owned_manual_rows():
    start=MAIN.index("@app.route('/api/pluggy/state', methods=['GET'])")
    end=MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])",start)
    route=MAIN[start:end]
    assert "FROM operacoes op" in route
    assert "op.detalhes LIKE '%' || i.item_id || '%'" in route
