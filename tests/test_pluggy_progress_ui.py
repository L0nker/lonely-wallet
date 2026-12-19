"""Regression tests for visible Pluggy progress during server-side automatic sync."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MAIN=(ROOT/"app"/"main.py").read_text(encoding="utf-8")
HTML=(ROOT/"app"/"templates"/"index.html").read_text(encoding="utf-8")


def test_hourly_scheduler_sync_updates_per_item_progress():
    assert "connection_progress_item_id = requested_item_id" in MAIN
    assert "_pluggy_set_connection_progress(connection_progress_item_id,15,'Iniciando sincronização',status='running',reset=True)" in MAIN
    assert "_pluggy_set_connection_progress(item_id,current_progress" in MAIN
    assert "_pluggy_set_connection_progress(item_id,done_progress" in MAIN
    assert "_pluggy_set_connection_progress(connection_progress_item_id,100,'Sincronização concluída',status='completed')" in MAIN


def test_pluggy_state_endpoint_exposes_progress_for_each_connection():
    state_start=MAIN.index("def pluggy_state():")
    state_end=MAIN.index("def _start_pluggy_item_sync_after_add(",state_start)
    state=MAIN[state_start:state_end]
    assert "_pluggy_get_connection_progress(item_data['item_id'])" in state
    assert "item_data['sync_progress'] = progress" in state
    assert "last_sync_status" in state


def test_registered_connection_card_renders_progress_bar_and_percent():
    start=HTML.index("async function loadPluggyState(){")
    end=HTML.index("function setPluggyConnectionProgress(",start)
    loader=HTML[start:end]
    assert "pluggy-item-progress" in loader
    assert "progressMarkup" in loader
    assert "aria-valuenow" in loader
    assert "Primeira sincronização em andamento" in loader


def test_open_pluggy_manager_refreshes_progress_and_close_stops_polling():
    assert "function startPluggyStatePolling()" in HTML
    assert "setInterval(()=>{" in HTML
    assert "},2000);" in HTML
    open_start=HTML.index("async function openPluggyManager(){")
    close_start=HTML.index("function closePluggyManager(){",open_start)
    assert "startPluggyStatePolling()" in HTML[open_start:close_start]
    close_end=HTML.index("async function clearPluggyImportedData(){",close_start)
    assert "stopPluggyStatePolling()" in HTML[close_start:close_end]


def test_connection_progress_bar_uses_full_available_card_width():
    start=HTML.index("async function loadPluggyState(){")
    end=HTML.index("function setPluggyConnectionProgress(",start)
    loader=HTML[start:end]
    assert ".pluggy-item-row.pluggy-connection-card .pluggy-item-progress{display:block;width:100%;max-width:none;" in HTML
    assert "pluggy-item-main" in loader
    assert "+progressMarkup+'</div>'" in loader
