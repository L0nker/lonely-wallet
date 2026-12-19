"""Regression tests for visible Pluggy progress during server-side automatic sync."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
MAIN=(ROOT/"app"/"main.py").read_text(encoding="utf-8")
HTML=(ROOT/"app"/"templates"/"index.html").read_text(encoding="utf-8")
README=(ROOT/"README.md").read_text(encoding="utf-8")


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
    assert ".pluggy-item-progress{width:100%;max-width:none;" in HTML


def test_progress_bar_is_full_width_below_connection_controls():
    start = HTML.index("return '<div class=\"pluggy-item-row pluggy-connection-card\"")
    end = HTML.index("';", start)
    markup = HTML[start:end]
    assert "pluggy-item-main" in markup
    assert markup.index("pluggy-item-actions") < markup.index("'+progressMarkup")
    assert "</div>'+progressMarkup+'</div>" in markup
    assert ".pluggy-manager-inline .pluggy-item-row.pluggy-connection-card{display:grid;grid-template-columns:minmax(0,1fr)" in HTML


def test_operational_notices_are_removed_from_settings_and_documented_in_readme():
    for message in (
        "As conexões Pluggy são verificadas automaticamente a cada 1 hora",
        "Atualização automática em segundo plano: das 10h às 18h",
        "Proteção da conta:</b> o acesso sempre exige nome de usuário e PIN",
    ):
        assert message not in HTML
    assert "das **10h às 18h (America/Sao_Paulo)**" in README
    assert "nome de usuário + PIN" in README
    assert "30 minutos sem atividade" in README
    assert "Ativos cadastrados manualmente e lançamentos digitados manualmente são preservados" in README
    assert "exclusivamente o botão **Excluir** na página **Lançamentos**" in README
