"""Ensure Pluggy synchronization is automatic-only in Settings."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


def test_pluggy_settings_has_no_manual_sync_all_or_per_connection_button():
    assert 'onclick="syncPluggy()"' not in HTML
    assert "Sincronizar tudo" not in HTML
    assert 'onclick="syncPluggyConnection(this.dataset.itemId,this)"' not in HTML
    assert "async function syncPluggyConnection(" not in HTML
    assert "async function syncPluggy()" not in HTML
    assert 'onclick="removePluggyItem(this.dataset.itemId)"' in HTML


def test_automatic_local_pluggy_polling_remains_enabled():
    assert "PLUGGY_POLL_INTERVAL_SECONDS = 300" in MAIN
    assert "PLUGGY_SCHEDULER_CHECK_SECONDS = 60" in MAIN
    assert "def _pluggy_local_poll_cycle(" in MAIN
    assert "_pluggy_sync_impl()" in MAIN
    assert "_start_pluggy_local_scheduler()" in MAIN
    assert "a cada 5 minutos" in HTML
    assert "automaticamente" in HTML


def test_readme_explains_automatic_sync_without_manual_buttons():
    assert "Sincronizar tudo" not in README
    assert "As conexões Pluggy são verificadas automaticamente a cada 5 minutos, mesmo com o navegador fechado." in README
    assert "agendador local automático" in README


def test_existing_pluggy_connections_are_displayed_inside_manage_api():
    manager_markup = HTML[HTML.index('<div id="pluggyManageModal"'):HTML.index('</div>\n  </div>\n', HTML.index('<div id="pluggyManageModal"'))]
    assert '<h4>Conexões cadastradas</h4>' in manager_markup
    assert 'id="pluggyState"' in manager_markup
    assert 'id="pluggyInvestments"' in manager_markup
    assert 'id="pluggyState"' not in HTML[HTML.index('</div>\n  </div>\n', HTML.index('<div id="pluggyManageModal"')):]


def test_pluggy_manager_uses_short_automatic_sync_message():
    assert "As conexões Pluggy são verificadas automaticamente a cada 5 minutos, mesmo com o navegador fechado." in HTML
    assert "Não é necessário configurar domínio, webhook, Cloudflare Tunnel ou acesso público." not in HTML
    assert "A importação usa os IDs externos das movimentações" not in HTML



def test_removed_pluggy_connections_disappear_from_active_list_but_remain_for_cleanup():
    start = HTML.index("async function loadPluggyState(){")
    end = HTML.index("\nasync function addPluggyItem(){", start)
    loader = HTML[start:end]
    assert "activeConnections=allConnections.filter(item=>Number(item.active)===1)" in loader
    assert "removedConnections=allConnections.filter(item=>Number(item.active)!==1)" in loader
    assert "activeConnections.map(item=>" in loader
    assert "removedConnections.map(item=>" in loader
    assert "Todas as conexões removidas" in loader
    assert "window.pluggyConnections=allConnections" in loader


def test_pluggy_imported_data_cleanup_only_targets_removed_connections():
    start = HTML.index("async function clearPluggyImportedData(){")
    end = HTML.index("\nasync function removePluggyItem(itemId){", start)
    cleaner = HTML[start:end]
    assert "filter(item=>Number(item.active)!==1)" in cleaner
    assert "const connections=all?removedConnections:removedConnections.filter(item=>item.item_id===itemId)" in cleaner
    assert "Os registros removidos e as credenciais serão preservados." in cleaner