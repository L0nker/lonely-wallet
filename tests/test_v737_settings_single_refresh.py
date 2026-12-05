from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_settings_header_has_one_combined_refresh_button():
    settings = HTML.split('<section id="page-seguranca"', 1)[1]
    header = settings.split('<div id="settingsApiSection"', 1)[0]
    assert header.count('id="settingsRefreshButton"') == 1
    assert 'onclick="refreshSettingsPage()"' in header
    assert "Atualizar status" not in settings


def test_combined_refresh_updates_account_and_api_integrations():
    assert "async function refreshSettingsPage()" in HTML
    function = HTML.split("async function refreshSettingsPage(){", 1)[1].split(
        "async function loadSecuritySettings(){", 1
    )[0]
    assert "loadSecuritySettings()" in function
    assert "loadAPIProviders()" in function
    assert "Promise.allSettled" in function


def test_settings_refresh_button_restores_itself_after_refresh():
    function = HTML.split("async function refreshSettingsPage(){", 1)[1].split(
        "async function loadSecuritySettings(){", 1
    )[0]
    assert "button.disabled=true" in function
    assert "button.disabled=false" in function
    assert "button.textContent=original" in function
