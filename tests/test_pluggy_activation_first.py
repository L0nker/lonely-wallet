"""Regression coverage for activation-first Pluggy registration."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MAIN=(ROOT/"app"/"main.py").read_text(encoding="utf-8")
HTML=(ROOT/"app"/"templates"/"index.html").read_text(encoding="utf-8")


def test_sync_queries_only_active_items_and_scopes_reconciliation():
    start=MAIN.index("def _pluggy_sync_impl():")
    end=MAIN.index("# Local-only polling:",start)
    sync=MAIN[start:end]
    assert "WHERE active=1 AND item_id=?" in sync
    assert "SELECT * FROM pluggy_items WHERE active=1 ORDER BY created_at" in sync
    assert "_reconcile_existing_pluggy_b3_duplicates(item_id)" in sync

    add_start=MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])")
    add_end=MAIN.index("@app.route('/api/pluggy/items/<item_id>/clear', methods=['POST'])",add_start)
    add=MAIN[add_start:add_end]
    assert "active=0" in add
    assert "_pluggy_request(" not in add
    assert "_start_pluggy_item_sync_after_add(" not in add

    toggle_start=MAIN.index("@app.route('/api/pluggy/items/<item_id>/status', methods=['PATCH'])")
    toggle_end=MAIN.index("PLUGGY_CONNECTION_PROGRESS = {}",toggle_start)
    toggle=MAIN[toggle_start:toggle_end]
    assert "UPDATE pluggy_items SET active=1" in toggle
    assert "_start_pluggy_item_sync_after_add(item_id)" in toggle


def test_ui_explains_that_inactive_item_id_is_saved_without_import():
    add_start=HTML.index("async function addPluggyItem(){")
    add_end=HTML.index("function pluggyManagerIsOpen(",add_start)
    add=HTML[add_start:add_end]
    assert "Ative a conexão para iniciar a importação." in add
    assert "waitForPluggyConnectionProgress(" not in add
    assert "Aguardando ativação para iniciar a importação" in HTML
