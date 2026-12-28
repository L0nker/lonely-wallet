"""Operation mutations must invalidate the durable dashboard snapshot to prevent ghost rows."""
import ast
import sqlite3
from types import SimpleNamespace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def _function(name):
    return next(node for node in TREE.body
                if isinstance(node, ast.FunctionDef) and node.name == name)


class _Clearable(dict):
    def clear(self):
        super().clear()
        self.was_cleared = True


class _SyncState(dict):
    def update(self, **kwargs):
        self.last_update = kwargs
        super().update(kwargs)


def test_operation_snapshot_invalidation_removes_dashboard_and_derived_snapshots():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY)")
    keys = [
        "dashboard", "positions", "calculated-totals",
        "proventos-dashboard", "operations-history", "historical-data",
        "unrelated-cache",
    ]
    con.executemany("INSERT INTO wallet_snapshot_cache VALUES(?)", [(key,) for key in keys])
    cache = _Clearable({"old": "value"})
    history = _Clearable({"old": "history"})
    sync = _SyncState({"status": "ready"})

    node = _function("_invalidate_operation_dashboard_snapshot")
    namespace = {
        "db": lambda: con,
        "_discard_legacy_dashboard_snapshot": lambda: True,
        "CACHE": cache,
        "_portfolio_history_cache": lambda: history,
        "_proventos_sync_cache": lambda: sync,
    }
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app/main.py", "exec"), namespace)
    assert namespace[node.name](con) == 6
    remaining = {row[0] for row in con.execute("SELECT cache_key FROM wallet_snapshot_cache")}
    assert remaining == {"unrelated-cache"}
    assert cache.was_cleared is True
    assert history.was_cleared is True
    assert sync.last_update == {"time": 0, "result": None, "signature": None}


def test_create_edit_single_delete_and_bulk_delete_invalidate_dashboard():
    collection_start = MAIN.index("@app.route('/api/operacoes', methods=['GET','POST'])")
    collection_end = MAIN.index("def clear_seed_snapshot_when_empty():", collection_start)
    collection_route = MAIN[collection_start:collection_end]
    assert "_invalidate_operation_dashboard_snapshot()" in collection_route

    bulk_start = MAIN.index("def excluir_operacoes_em_massa():")
    single_start = MAIN.index("@app.route('/api/operacoes/<int:op_id>', methods=['DELETE','PUT'])", bulk_start)
    bulk_route = MAIN[bulk_start:single_start]
    assert "_invalidate_operation_dashboard_snapshot(con)" in bulk_route

    single_end = MAIN.index("@app.route('/api/proventos', methods=['GET'])", single_start)
    single_route = MAIN[single_start:single_end]
    assert "_invalidate_operation_dashboard_snapshot()" in single_route
    assert "already_deleted=True" in single_route


def test_stale_delete_is_idempotent_and_refreshes_the_history_ui():
    start = MAIN.index("def delete_operacao(op_id):")
    end = MAIN.index("@app.route('/api/proventos', methods=['GET'])", start)
    route = MAIN[start:end]
    missing_start = route.index("if not current:")
    first_delete = route.index("if request.method == 'DELETE':", missing_start)
    second_delete = route.index("if request.method == 'DELETE':", first_delete + 1)
    missing_branch = route[missing_start:second_delete]
    assert "request.method == 'DELETE'" in missing_branch
    assert "already_deleted=True" in missing_branch
    assert "_invalidate_operation_dashboard_snapshot()" in missing_branch
    assert "const result=await api('/api/operacoes/'+id,{method:'DELETE',skipAutoRefresh:true});" in HTML
    assert "Este lançamento já havia sido excluído. Histórico atualizado." in HTML



def test_operation_snapshot_invalidation_discards_legacy_json_snapshot(tmp_path):
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY)")
    legacy_file = tmp_path / "dashboard_cache.json"
    legacy_file.write_text('{"payload":{"operacoes":[{"ticker":"OLD1"}]}}', encoding="utf-8")

    discard = _function("_discard_legacy_dashboard_snapshot")
    invalidator = _function("_invalidate_operation_dashboard_snapshot")
    namespace = {
        "Path": Path,
        "active_dashboard_cache_path": lambda: str(legacy_file),
        "app": SimpleNamespace(logger=SimpleNamespace(warning=lambda *args: None)),
        "db": lambda: con,
        "_discard_legacy_dashboard_snapshot": None,
        "CACHE": _Clearable({"old": "value"}),
        "_portfolio_history_cache": lambda: _Clearable({"old": "history"}),
        "_proventos_sync_cache": lambda: _SyncState({"status": "ready"}),
    }
    exec(compile(ast.Module(body=[discard, invalidator], type_ignores=[]),
                 "app/main.py", "exec"), namespace)
    namespace["_invalidate_operation_dashboard_snapshot"](con)
    assert not legacy_file.exists()



def test_sale_create_rechecks_future_position_under_sqlite_write_reservation():
    route_start = MAIN.index("@app.route('/api/operacoes', methods=['GET','POST'])")
    route_end = MAIN.index("def clear_seed_snapshot_when_empty():", route_start)
    route = MAIN[route_start:route_end]
    assert "payload, error = valid_operation(" in route
    lock = route.index("con.execute('BEGIN IMMEDIATE')")
    check = route.index("sale_breaks_future_position(payload[0], payload[5], -float(payload[3]))")
    insert = route.index("INSERT INTO operacoes")
    commit = route.index("con.commit()", insert)
    assert lock < check < insert < commit


def test_single_operation_edit_and_delete_are_serialized_with_future_sale_validation():
    route_start = MAIN.index("@app.route('/api/operacoes/<int:op_id>', methods=['DELETE','PUT'])")
    route_end = MAIN.index("@app.route('/api/proventos', methods=['GET'])", route_start)
    route = MAIN[route_start:route_end]
    assert "con.execute('BEGIN IMMEDIATE')" in route
    assert "sale_breaks_future_position(current['ticker'], effective_day, 0.0, {op_id})" in route
    assert "sale_breaks_future_position(current['ticker'], old_effective_day, 0.0, {op_id})" in route
    assert "sale_breaks_future_position(ticker, effective_day, delta, {op_id})" in route
    assert "if con.in_transaction:" in route and "con.rollback()" in route



def test_bulk_delete_rechecks_snapshot_after_backup_and_serializes_final_validation():
    start = MAIN.index("def excluir_operacoes_em_massa():")
    end = MAIN.index("@app.route('/api/operacoes/<int:op_id>'", start)
    route = MAIN[start:end]
    version = route.index("PRAGMA data_version")
    backup = route.index("backup_path = create_predelete_backup()")
    lock = route.index("con.execute('BEGIN IMMEDIATE')")
    version_check = route.index("current_data_version = int(con.execute('PRAGMA data_version')")
    reselect = route.index("ids, selected = load_rows()", route.index("# Re-read and revalidate"))
    guard = route.index("validation_error = validate_future_sales(ids, selected)", reselect)
    delete = route.index("con.execute(f'DELETE FROM operacoes")
    assert version < backup < lock < version_check < reselect < guard < delete
    assert "current_data_version != backup_data_version" in route
