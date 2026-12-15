from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_header_uses_compact_icon_menu_and_settings_shortcut():
    header = HTML[HTML.index('<header class="top">'):HTML.index('</header>', HTML.index('<header class="top">'))]
    assert 'id="mobileHeaderMenuToggle"' in header
    assert header.index('id="mobileHeaderMenuToggle"') < header.index('class="brand-logo"')
    assert 'class="brand-icon"' in header
    assert 'mobile-menu-only-b3-import' not in header
    assert 'id="settingsShortcut"' in header
    assert 'data-app-tooltip="Configurações"' in header
    assert 'aria-label="Configurações"' in header
    assert header.index('id="favoritesShortcut"') < header.index('id="settingsShortcut"') < header.index('class="primary"') < header.index('logout-top-btn')
    assert "onclick=\"showPage('seguranca')\"" in header
    assert "onclick=\"openModal('op')\"" in header
    assert 'onclick="securityLogout()"' in header
    assert 'id="themeToggle"' in header and 'id="privacyToggle"' in header
    assert '.brand-logo{display:none!important}' in HTML
    assert '.brand-icon{display:block!important' in HTML
    assert "setAttribute('src',paths.icon)" in HTML
    assert 'function isCompactMobileHeaderViewport()' in HTML
    assert '(max-width:900px) and (orientation: landscape) and (pointer: coarse)' in HTML
    assert 'id="v7-0-30-mobile-landscape-header"' in HTML
    assert '.topright #settingsShortcut{grid-column:2!important;grid-row:3!important}' in HTML


def test_b3_import_remains_on_launchings_page_before_import_manager_only():
    page_start = HTML.index('id="page-lancamentos"')
    page_end = HTML.index('id="page-favoritos"', page_start)
    page = HTML[page_start:page_end]
    import_button = 'onclick="openB3Import()">⇧ Importar tabela da B3</button>'
    edit_button = 'onclick="openB3ImportsManager()">▤ Editar importações da B3</button>'
    assert import_button in page and edit_button in page
    assert page.index(import_button) < page.index(edit_button)
    assert 'mobile-menu-only-b3-import' not in HTML


def test_positions_bar_is_a_two_color_gradient_with_no_third_segment():
    assert 'linear-gradient(90deg,#20bd82 0%,#20bd82 ${positivePct}%,#f17898 ${positivePct}%,#f17898 100%)' in HTML
    assert 'class="insight-bar-fill"' in HTML
    assert 'class="neutral"' not in HTML
    assert 'neutralPct' not in HTML


def test_desktop_settings_gear_is_immediately_after_favorites_and_uses_project_tooltip():
    header = HTML[HTML.index('<header class="top">'):HTML.index('</header>', HTML.index('<header class="top">'))]
    favorites_end = header.index('</button>', header.index('id="favoritesShortcut"')) + len('</button>')
    settings_start = header.index('id="settingsShortcut"')
    gap = header[favorites_end:settings_start]
    assert gap.count('<button') == 1
    assert 'settings-shortcut-btn' in gap
    assert settings_start < header.index('class="primary"') < header.index('logout-top-btn')
    assert 'data-app-tooltip="Configurações"' in header
    assert 'cursor:help' not in HTML
