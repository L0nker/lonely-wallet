from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_settings_header_has_no_manual_refresh_button():
    settings = HTML.split('<section id="page-seguranca"', 1)[1]
    header = settings.split('<div id="settingsApiSection"', 1)[0]
    assert "<h1>Configurações</h1>" in header
    assert 'id="settingsRefreshButton"' not in header
    assert "refreshSettingsPage" not in HTML


def test_settings_data_loads_automatically_when_the_page_is_opened():
    navigation = HTML.split(
        "function showPage(name,historyMode='push',requestedMarketTab=null){", 1
    )[1].split("document.getElementById('nav').addEventListener('click'", 1)[0]
    assert "if(name==='seguranca'){loadAPIProviders();loadSecuritySettings();}" in navigation
    security_loader = HTML.split("async function loadSecuritySettings(){", 1)[1]
    assert "if(d.can_manage_users===true)await loadManagedUsers();" in security_loader
