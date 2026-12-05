from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def section(start, end):
    a = HTML.index(start)
    b = HTML.index(end, a + len(start))
    return HTML[a:b]


def test_settings_page_has_one_refresh_action_for_account_and_api_status():
    page = section('<section id="page-seguranca"', "{% if current_user_role in ['master','admin'] %}<div class=\"modalback\" id=\"managedUserEditorBack\"")
    assert 'id="settingsRefreshButton"' in page
    assert 'onclick="refreshSettingsPage()"' in page
    assert "Atualizar status" not in page
    assert 'onclick="loadAPIProviders()"' not in page
    assert "async function refreshSettingsPage()" in HTML
    function = section("async function refreshSettingsPage(){", "async function loadSecuritySettings(){")
    assert "loadSecuritySettings()" in function
    assert "loadAPIProviders()" in function


def test_rankings_market_and_asset_tabs_use_capsule_reference_style():
    css = section('<style id="v7-0-37-settings-ranking-pluggy-action-polish">', "</style>")
    for selector in (".market-hub-tab,", ".asset-rankings-toolbar button{", ".market-hub-tab.active", ".asset-rankings-toolbar button.active"):
        assert selector in css
    assert "border-radius:999px!important" in css
    assert "background:#1e232e!important" in css
    assert "background:#f5f6f8!important" in css
    assert "color:#171a22!important" in css
    assert "body.light-theme .market-hub-tab.active" in css


def test_pluggy_connections_are_inside_manage_api_panel():
    renderer = section("function renderAPIProviders(){", "\nasync function loadPluggyState(")
    manage = renderer.index('id="pluggyManageModal"')
    connections = renderer.index("<h4>Conexões MeuPluggy</h4>")
    assert connections > manage
    assert "pluggyItemLabel" in renderer[manage:connections + 1000]
    assert "pluggyItemId" in renderer[manage:connections + 1000]
    assert 'id="pluggyState"' in renderer[manage:]
    assert 'id="pluggyInvestments"' in renderer[manage:]
    assert 'id="pluggyManageToggle"' in renderer
    assert "Gerenciar API" in renderer


def test_pluggy_sync_all_open_and_per_connection_actions_have_semantic_colors():
    renderer = section("function renderAPIProviders(){", "\nasync function loadPluggyState(")
    assert "api-action-success api-action-test" in renderer
    assert "api-action-warning" in renderer
    assert "api-action-remove" in renderer
    assert "api-action-sync-all" in renderer
    assert "api-action-purple" in renderer
    state = section("async function loadPluggyState(){", "\nfunction pluggyManagerIsOpen(")
    assert "api-action-success api-action-sync" in state
    assert "api-action-remove" in state


def test_action_palette_maps_test_sync_disable_remove_and_meupluggy():
    css = section('<style id="v7-0-37-settings-ranking-pluggy-action-polish">', "</style>")
    assert ".api-action-success" in css and "background:#138b63!important" in css
    assert ".api-action-warning" in css and "background:#f2c14e!important" in css
    assert ".api-action-remove" in css and "background:#dc3545!important" in css
    assert ".api-action-purple" in css and "background:#7040a7!important" in css


def test_pluggy_manager_layout_is_responsive_and_keeps_connections_full_width():
    css = section('<style id="v7-0-37-settings-ranking-pluggy-action-polish">', "</style>")
    assert ".pluggy-connections-section" in css
    assert "grid-template-columns:minmax(0,1fr)!important" in css
    assert "@media(max-width:620px)" in css
    assert ".pluggy-connection-actions>*{width:100%!important" in css
    assert ".pluggy-item-row{align-items:flex-start!important;flex-direction:column!important}" in css


def test_master_irreversible_badge_is_removed_without_removing_account_safety_copy():
    page = section('<section id="page-seguranca"', "{% if current_user_role in ['master','admin'] %}<div class=\"modalback\" id=\"managedUserEditorBack\"")
    assert 'id="securityDeleteAccountBadge"' not in page
    assert "Master · Ação irreversível" not in page
    assert 'id="securityDeleteAccountTitle"' in page
    assert 'id="securityDeleteAccountDescription"' in page
    assert 'id="securityDeleteAccountButton"' in page
    assert "deleteBadge" not in HTML


def test_version_remains_7037():
    assert VERSION == "7.0.37"
