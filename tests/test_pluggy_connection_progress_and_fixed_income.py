"""Regression checks for the Pluggy income filter and connection progress UI."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_connection_form_has_accessible_zero_to_one_hundred_progress_bar():
    assert 'id="pluggyConnectionProgress"' in HTML
    assert 'id="pluggyConnectionProgressTrack"' in HTML
    assert 'role="progressbar"' in HTML
    assert 'aria-valuemin="0"' in HTML
    assert 'aria-valuemax="100"' in HTML
    assert "function setPluggyConnectionProgress(" in HTML
    assert "async function waitForPluggyConnectionProgress(" in HTML


def test_progress_endpoint_exposes_the_background_sync_state():
    assert "PLUGGY_CONNECTION_PROGRESS = {}" in MAIN
    assert "def _pluggy_set_connection_progress(" in MAIN
    assert "def _pluggy_get_connection_progress(" in MAIN
    assert "@app.route('/api/pluggy/items/<item_id>/progress', methods=['GET'])" in MAIN
    helper=MAIN[MAIN.index("def _pluggy_set_connection_progress("):MAIN.index("def _pluggy_get_connection_progress(")]
    assert "active_scope_key()" in helper
    assert "PLUGGY_CONNECTION_PROGRESS_LOCK" in helper


def test_fixed_income_movements_are_imported_as_executed_launches():
    start=MAIN.index("def _pluggy_import_investment_transaction(")
    end=MAIN.index("def _pluggy_clear_fixed_income_imports(", start)
    importer=MAIN[start:end]
    assert "if asset_type == 'renda_fixa':" not in importer
    assert "investment_pending = investment_status in ('PENDING', 'PENDENTE')" in importer
    assert "if not investment_pending and operation_side and ticker and trade_date and qty > 0:" in importer
    sync=MAIN[MAIN.index("def _pluggy_sync_impl():"):MAIN.index("# Local-only polling:")]
    assert "_pluggy_clear_fixed_income_imports(item_id,investments,now_text)" in sync
    assert "if asset_type == 'renda_fixa':" not in sync
    cleanup=MAIN[MAIN.index("def _pluggy_clear_fixed_income_imports("):MAIN.index("def _pluggy_launch_page_data(")]
    assert "return {'operations': 0, 'dividends': 0, 'transactions': 0}" in cleanup
    assert "DELETE FROM operacoes" not in cleanup

def test_investment_transaction_importer_keeps_the_external_id_guard_for_all_asset_classes():
    start = MAIN.index("def _pluggy_import_investment_transaction(")
    end = MAIN.index("def _pluggy_clear_fixed_income_imports(", start)
    importer = MAIN[start:end]
    assert "external_id = str(movement.get('id') or '').strip()" in importer
    assert "if not external_id:" in importer
    assert "return 'sem_id'" in importer
    assert "investment_pending = investment_status in ('PENDING', 'PENDENTE')" in importer
    assert "if not investment_pending and operation_side and ticker and trade_date and qty > 0:" in importer
