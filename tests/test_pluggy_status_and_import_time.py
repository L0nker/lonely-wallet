"""Regression tests for Pluggy localized status and actual import timestamps."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_pluggy_last_import_timestamp_is_persisted_only_when_source_data_changes():
    assert "CREATE TABLE IF NOT EXISTS pluggy_import_status" in MAIN
    assert "AS last_imported_at" in MAIN
    sync_start = MAIN.index("def _pluggy_sync_impl():")
    sync_end = MAIN.index("# Local-only polling:", sync_start)
    sync = MAIN[sync_start:sync_end]
    assert "item_has_new_data = False" in sync
    assert "previous_investment" in sync
    assert "SELECT 1 FROM pluggy_investment_transactions WHERE transaction_id=? AND item_id=?" in sync
    assert "if item_has_new_data:" in sync
    assert "INSERT INTO pluggy_import_status(item_id,last_imported_at)" in sync


def test_explicit_clear_resets_last_import_timestamp():
    clear_start = MAIN.index("def pluggy_clear_item_data(item_id):")
    clear_end = MAIN.index("@app.route('/api/pluggy/items/<item_id>', methods=['DELETE'])", clear_start)
    clear = MAIN[clear_start:clear_end]
    assert "DELETE FROM pluggy_import_status WHERE item_id=?" in clear


def test_pluggy_connection_status_is_localized_and_shows_both_timestamps():
    assert "UPDATED:'Atualizado'" in HTML
    assert "UPDATING:'Atualizando'" in HTML
    assert "syncState==='running'?'Atualizando'" in HTML
    assert "Última verificação concluída: " in HTML
    assert "Última importação de novos dados: " in HTML
    assert "escapeHTML(connectionStatus)" in HTML
