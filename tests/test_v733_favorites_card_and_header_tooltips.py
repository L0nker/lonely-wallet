from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_privacy_and_theme_buttons_have_project_tooltip_labels():
    header = block_after(HTML, '<header class="top">', '</header>')
    privacy = block_after(header, 'id="privacyToggle"', '</button>')
    theme = block_after(header, 'id="themeToggle"', '</button>')
    assert 'data-app-tooltip="Visualizar / ocultar valores"' in privacy
    assert 'data-app-tooltip="Tema claro / escuro"' in theme
    assert 'cursor:pointer!important' in block_after(HTML, '<style id="v7-0-33-favorites-list-card-and-header-tooltips">', '</style>')


def test_tooltip_labels_are_restored_when_state_changes():
    theme_logic = block_after(HTML, 'function applyTheme(light){', 'function toggleTheme(){')
    privacy_logic = block_after(HTML, 'function applyPrivacy(hidden){', 'function togglePrivacy(){')
    assert "b.setAttribute('data-app-tooltip','Tema claro / escuro')" in theme_logic
    assert "b.setAttribute('data-app-tooltip','Visualizar / ocultar valores')" in privacy_logic
    assert "light?'Ativar tema escuro':'Ativar tema claro'" in theme_logic
    assert "hidden?'Mostrar valores':'Ocultar valores'" in privacy_logic


def test_favorites_list_is_wrapped_in_project_panel():
    favorites = block_after(HTML, '<section id="page-favoritos"', '<section id="page-seguranca"')
    assert '<div class="panel favorites-list-panel">' in favorites
    assert 'class="sectionhead favorites-list-head"' in favorites
    assert 'id="favoriteQuotesProgress"' in favorites
    assert 'id="favoriteAssetGroups"' in favorites
    css = block_after(HTML, '<style id="v7-0-33-favorites-list-card-and-header-tooltips">', '</style>')
    for token in ('background:var(--panel)', 'border:1px solid var(--line)', 'border-radius:12px', 'var(--panel2,var(--bg))', '@media(max-width:760px)'):
        assert token in css


def test_release_metadata_is_733():
    assert (ROOT / 'VERSION').read_text(encoding='utf-8').strip() == CURRENT_VERSION
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2



def test_settings_button_uses_redesigned_project_gear_and_is_centered():
    header = block_after(HTML, '<header class="top">', '</header>')
    settings = block_after(header, 'id="settingsShortcut"', '</button>')
    assert '<svg viewBox="0 0 24 24" aria-hidden="true">' in settings
    assert settings.count('<path ') == 1
    assert settings.count('<circle ') == 2
    assert 'stroke="currentColor"' not in settings  # color is supplied by the shared SVG CSS
    assert 'settings-gear-icon' not in settings
    css = block_after(HTML, '<style id="v7-0-33-settings-button-centering">', '</style>')
    for token in ('display:inline-flex', 'align-items:center', 'justify-content:center', 'svg{display:block', 'margin:auto', 'stroke:currentColor', 'stroke-linejoin:round'):
        assert token in css
    assert 'data-app-tooltip="Configurações"' in settings
    assert "showPage('seguranca')" in settings
    assert not (ROOT / 'app/static/lonely-wallet-settings-gear.png').exists()