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
    assert "async function togglePluggyItem(itemId,enable)" in HTML
    assert "async function removePluggyItem(itemId)" in HTML
    assert "onclick=\"togglePluggyItem(this.dataset.itemId," in HTML
    assert 'onclick="removePluggyItem(this.dataset.itemId)"' in HTML


def test_automatic_local_pluggy_polling_remains_enabled():
    assert "PLUGGY_POLL_INTERVAL_SECONDS = 3600" in MAIN
    assert "PLUGGY_SCHEDULER_CHECK_SECONDS = 60" in MAIN
    assert "def _pluggy_local_poll_cycle(" in MAIN
    assert "_pluggy_sync_impl()" in MAIN
    assert "_start_pluggy_local_scheduler()" in MAIN
    assert "a cada 1 hora" not in HTML
    assert "a cada 1 hora" in README
    assert "automaticamente" in README


def test_readme_explains_automatic_sync_without_manual_buttons():
    assert "Sincronizar tudo" not in README
    assert "somente as que estiverem ativadas recebem consultas e importações" in README
    assert "agendador local automático" in README


def test_existing_pluggy_connections_are_displayed_inside_manage_api():
    manager_markup = HTML[HTML.index('<div id="pluggyManageModal"'):HTML.index('</div>\n  </div>\n', HTML.index('<div id="pluggyManageModal"'))]
    assert '<h4>Conexões cadastradas</h4>' in manager_markup
    assert 'id="pluggyState"' in manager_markup
    assert 'id="pluggyInvestments"' in manager_markup
    assert 'id="pluggyState"' not in HTML[HTML.index('</div>\n  </div>\n', HTML.index('<div id="pluggyManageModal"')):]


def test_automatic_schedule_and_security_details_are_not_shown_as_large_settings_notices():
    assert "As conexões Pluggy são verificadas automaticamente a cada 1 hora" not in HTML
    assert "Atualização automática em segundo plano: das 10h às 18h" not in HTML
    assert "apiQuoteRotationSummary" not in HTML
    assert "apiQuoteSourceStatus" not in HTML
    assert "Proteção da conta:</b> o acesso sempre exige nome de usuário e PIN" not in HTML
    assert "a cada 1 hora" in README
    assert "30 minutos sem atividade" in README
    assert "Ao reiniciar o Docker/processo da aplicação, as sessões anteriores são invalidadas e será necessário entrar novamente." in README



def test_disabled_pluggy_connections_remain_visible_and_are_available_for_cleanup():
    start = HTML.index("async function loadPluggyState(){")
    end = HTML.index("\nasync function addPluggyItem(){", start)
    loader = HTML[start:end]
    assert "removedConnections=allConnections.filter(item=>Number(item.active)!==1)" in loader
    assert "visibleConnections=allConnections.filter(item=>!String(item.removed_at||'').trim())" in loader
    assert "visibleConnections.map(item=>" in loader
    assert "pluggy-item-name '+(isActive?'is-active':'is-inactive')" in loader
    assert "const removeButton=" in loader
    assert "Apagar dados" not in loader
    assert "clearPluggyItemDataFromRow" not in HTML
    assert 'onclick="clearPluggyImportedData()"' in HTML
    assert 'id="pluggyClearItemSelect"' in HTML
    assert "Dados recebidos · " not in loader
    assert "removedConnectionsPendingClear=removedConnections.filter(item=>Number(item.imported_data_count||0)>0)" in loader
    assert "removedConnectionsPendingClear.map(item=>" in loader
    assert "Todas as conexões desativadas ou removidas com dados" in loader
    assert "window.pluggyConnections=allConnections" in loader
    assert "window.pluggyConnectionsPendingClear=removedConnectionsPendingClear" in loader


def test_pluggy_imported_data_cleanup_only_targets_removed_connections():
    start = HTML.index("async function clearPluggyImportedData(){")
    end = HTML.index("\nasync function togglePluggyItem(itemId,enable){", start)
    cleaner = HTML[start:end]
    assert "window.pluggyConnectionsPendingClear||[]" in cleaner
    assert "const connections=all?removedConnections:removedConnections.filter(item=>item.item_id===itemId)" in cleaner
    assert "Não há conexões desativadas ou removidas com dados pendentes de limpeza." in cleaner
    assert "Os registros removidos e as credenciais serão preservados." in cleaner

def test_removed_pluggy_connections_are_offered_for_cleanup_only_while_data_remains():
    state_start = MAIN.index("@app.route('/api/pluggy/state', methods=['GET'])")
    state_end = MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])", state_start)
    state_query = MAIN[state_start:state_end]
    for table in (
        'pluggy_investments',
        'pluggy_investment_transactions',
        'pluggy_position_snapshots',
        'pluggy_transactions',
        'pluggy_accounts',
    ):
        assert f'FROM {table}' in state_query
    assert 'AS imported_data_count' in state_query

    loader_start = HTML.index("async function loadPluggyState(){")
    loader_end = HTML.index("\nasync function addPluggyItem(){", loader_start)
    loader = HTML[loader_start:loader_end]
    assert "removedConnectionsPendingClear=removedConnections.filter(item=>Number(item.imported_data_count||0)>0)" in loader
    assert "window.pluggyConnectionsPendingClear=removedConnectionsPendingClear" in loader
    assert "removedConnectionsPendingClear.map(item=>" in loader
    assert "Todas as conexões desativadas ou removidas com dados" in loader

    cleaner_start = HTML.index("async function clearPluggyImportedData(){")
    cleaner_end = HTML.index("\nasync function togglePluggyItem(itemId,enable){", cleaner_start)
    cleaner = HTML[cleaner_start:cleaner_end]
    assert "window.pluggyConnectionsPendingClear||[]" in cleaner
    assert "Não há conexões desativadas ou removidas com dados pendentes de limpeza." in cleaner
def test_adding_pluggy_item_only_stores_item_id_until_activation():
    route_start = MAIN.index("@app.route('/api/pluggy/items', methods=['POST'])")
    route_end = MAIN.index("@app.route('/api/pluggy/items/<item_id>/clear', methods=['POST'])", route_start)
    route = MAIN[route_start:route_end]
    assert "VALUES(?,?,?,?,?,0,'',?,?)" in route
    assert "active=0" in route
    assert "sync_started=False" in route
    assert "_pluggy_request(" not in route
    assert "_start_pluggy_item_sync_after_add(" not in route

    add_start = HTML.index("async function addPluggyItem(){")
    add_end = HTML.index("function pluggyManagerIsOpen(", add_start)
    add_ui = HTML[add_start:add_end]
    assert "Nenhum dado será consultado ou importado até você clicar em Ativar." in add_ui
    assert "Ative a conexão para iniciar a importação." in add_ui
    assert "waitForPluggyConnectionProgress(" not in add_ui


def test_activation_starts_import_while_scheduler_only_selects_active_items():
    toggle_start = MAIN.index("@app.route('/api/pluggy/items/<item_id>/status', methods=['PATCH'])")
    toggle_end = MAIN.index("PLUGGY_CONNECTION_PROGRESS = {}", toggle_start)
    toggle = MAIN[toggle_start:toggle_end]
    assert "'UPDATE pluggy_items SET active=1,last_synced_at=?,updated_at=? WHERE item_id=?'" in toggle
    assert "_start_pluggy_item_sync_after_add(item_id)" in toggle
    scheduler_start = MAIN.index("def _pluggy_local_poll_cycle(")
    scheduler_end = MAIN.index("BACKGROUND_CACHE_REFRESH_STATE_KEY", scheduler_start)
    assert "FROM pluggy_items WHERE active=1 ORDER BY created_at" in MAIN[scheduler_start:scheduler_end]


def test_b3_duplicate_reconciliation_is_scoped_to_the_active_item():
    helper_start = MAIN.index("def _reconcile_existing_pluggy_b3_duplicates(item_id=None):")
    helper_end = MAIN.index("_PLUGGY_VARIABLE_ASSET_TYPES", helper_start)
    helper = MAIN[helper_start:helper_end]
    assert "if requested_item_id and operation_item_id != requested_item_id:" in helper
    assert "WHERE item_id=?" in helper
    sync_start = MAIN.index("def _pluggy_sync_impl():")
    sync_end = MAIN.index("# Local-only polling:", sync_start)
    sync = MAIN[sync_start:sync_end]
    assert "_reconcile_existing_pluggy_b3_duplicates(item_id)" in sync
    assert "_reconcile_existing_pluggy_b3_duplicates()" not in sync


def test_connection_progress_is_persisted_in_process_and_exposed_by_the_server():
    assert "PLUGGY_CONNECTION_PROGRESS = {}" in MAIN
    assert "def _pluggy_set_connection_progress(" in MAIN
    assert "def _pluggy_get_connection_progress(" in MAIN
    assert "@app.route('/api/pluggy/items/<item_id>/progress', methods=['GET'])" in MAIN
    assert "done_progress=25+int(55*investment_index" in MAIN
    assert "connection_progress_item_id,95,'Atualizando o Resumo'" in MAIN


def test_fixed_income_transactions_are_ignored_and_old_imports_are_cleaned():
    importer=MAIN[MAIN.index("def _pluggy_import_investment_transaction("):MAIN.index("\n\n@app.route('/api/pluggy/state'",MAIN.index("def _pluggy_import_investment_transaction("))]
    assert "if asset_type == 'renda_fixa':" in importer
    assert "return 'fixed_income_ignored'" in importer
    sync=MAIN[MAIN.index("def _pluggy_sync_impl():"):MAIN.index("# Local-only polling:")]
    assert "_pluggy_clear_fixed_income_imports(item_id,investments,now_text)" in sync
    assert "if asset_type == 'renda_fixa':" in sync


def test_readme_explains_that_clear_imported_data_preserves_manual_assets_and_operations():
    assert "Ativos cadastrados manualmente e lançamentos digitados manualmente não são apagados por essa ação" in README
    assert "exclusivamente o botão **Excluir** na página **Lançamentos**" in README
