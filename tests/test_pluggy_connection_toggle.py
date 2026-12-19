"""Regression tests for Pluggy connection activation/deactivation UI and sync flow."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_connection_status_endpoint_preserves_imports_and_starts_sync_on_activation():
    start = MAIN.index("@app.route('/api/pluggy/items/<item_id>/status', methods=['PATCH'])")
    end = MAIN.index("PLUGGY_CONNECTION_PROGRESS = {}", start)
    route = MAIN[start:end]
    assert "'UPDATE pluggy_items SET active=0,updated_at=? WHERE item_id=?'" in route
    assert "'UPDATE pluggy_items SET active=1,last_synced_at=?,updated_at=? WHERE item_id=?'" in route
    assert "_start_pluggy_item_sync_after_add(item_id)" in route
    assert "PLUGGY_SYNC_LOCK.acquire(blocking=False)" in route


def test_disabled_items_are_excluded_from_the_automatic_scheduler():
    start = MAIN.index("def _pluggy_local_poll_cycle(")
    end = MAIN.index("BACKGROUND_CACHE_REFRESH_STATE_KEY", start)
    scheduler = MAIN[start:end]
    assert "FROM pluggy_items WHERE active=1 ORDER BY created_at" in scheduler


def test_imported_data_can_only_be_cleared_when_connection_is_disabled():
    start = MAIN.index("def pluggy_clear_item_data(item_id):")
    end = MAIN.index("@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])", start)
    clear = MAIN[start:end]
    assert "if int(item['active'] or 0) == 1:" in clear
    assert "DELETE FROM pluggy_import_status WHERE item_id=?" in clear


def test_connection_cards_use_toggle_and_remove_without_inline_clear_action():
    start = HTML.index("async function loadPluggyState(){")
    end = HTML.index("function setPluggyConnectionProgress(", start)
    loader = HTML[start:end]
    assert "const toggleLabel=isActive?'Desativar':'Ativar'" in loader
    assert "onclick=\"togglePluggyItem(this.dataset.itemId," in loader
    assert "importedCount" not in loader
    assert "clearPluggyItemDataFromRow" not in HTML
    assert "Apagar dados" not in loader
    assert "clearPluggyImportedData()" in HTML
    assert 'id="pluggyClearItemSelect"' in HTML
    assert "Dados recebidos · " not in loader
    assert "movimentações de investimento</div>" in loader
    assert "pluggy-item-name '+(isActive?'is-active':'is-inactive')" in loader
    assert "const removeButton=" in loader
    assert 'onclick="removePluggyItem(this.dataset.itemId)"' in loader


def test_toggle_api_uses_patch_and_preserves_data_when_disabling():
    start = HTML.index("async function togglePluggyItem(itemId,enable){")
    end = HTML.index("async function savePluggyCredentials(", start)
    toggle = HTML[start:end]
    assert "'/status'" in toggle
    assert "JSON.stringify({active:Boolean(enable)})" in toggle
    assert "Os dados importados serão preservados" in toggle


def test_remove_endpoint_hides_connection_but_preserves_imported_data():
    start = MAIN.index("@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])")
    end = MAIN.index("PLUGGY_SYNC_LOCK = threading.Lock()", start)
    route = MAIN[start:end]
    assert "removed_at" in route
    assert "UPDATE pluggy_items SET active=0,removed_at=?,updated_at=?" in route
    assert "data_preserved=True" in route
    assert "DELETE FROM pluggy_items" not in route


def test_removed_connections_are_hidden_and_can_be_readded_after_cleanup():
    assert "ALTER TABLE pluggy_items ADD COLUMN removed_at TEXT NOT NULL DEFAULT ''" in MAIN
    start = MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])")
    end = MAIN.index("@app.route('/api/pluggy/items/<item_id>/clear', methods=['POST'])", start)
    add = MAIN[start:end]
    assert "active=0" in add
    assert "removed_at=''" in add
    assert "sync_started=False" in add
    assert "_pluggy_request(" not in add
    assert "_start_pluggy_item_sync_after_add(" not in add
    start = HTML.index("async function removePluggyItem(itemId){")
    end = HTML.index("async function savePluggyCredentials(", start)
    remove = HTML[start:end]
    assert "method:'DELETE'" in remove
    assert "Os dados já importados serão preservados" in remove


    assert "ALTER TABLE pluggy_items ADD COLUMN removed_at TEXT NOT NULL DEFAULT ''" in MAIN
    assert "active=1,removed_at='',updated_at=excluded.updated_at" in MAIN
    start = HTML.index("async function removePluggyItem(itemId){")
    end = HTML.index("async function savePluggyCredentials(", start)
    remove = HTML[start:end]
    assert "method:'DELETE'" in remove
    assert "Os dados já importados serão preservados" in remove


def test_add_route_registers_inactive_item_id_without_importing():
    start = MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])")
    end = MAIN.index("@app.route('/api/pluggy/items/<item_id>/clear', methods=['POST'])", start)
    route = MAIN[start:end]
    assert "active=0" in route
    assert "_pluggy_request(" not in route
    assert "_start_pluggy_item_sync_after_add(" not in route
    assert "sync_started=False" in route
