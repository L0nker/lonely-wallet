from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_header_uses_compact_icon_and_menu_keeps_all_requested_actions():
    header = HTML[HTML.index('<header class="top">'):HTML.index('</header>', HTML.index('<header class="top">'))]
    assert 'id="mobileHeaderMenuToggle"' in header
    assert header.index('id="mobileHeaderMenuToggle"') < header.index('class="brand-logo"')
    assert 'class="brand-icon"' in header
    assert 'Importar tabela da B3' not in header
    assert 'id="settingsShortcut"' in header
    assert 'data-tooltip="Configurações"' in header
    assert 'cursor:help' not in header
    assert 'onclick="closeMobileHeaderMenu();openModal(\'op\')"' in header
    assert 'onclick="closeMobileHeaderMenu();securityLogout()"' in header
    assert 'id="themeToggle"' in header
    assert 'id="privacyToggle"' in header
    assert 'id="favoritesShortcut"' in header
    assert '.brand-logo{display:none!important}' in HTML
    assert '.brand-icon{display:block!important' in HTML
    assert 'setAttribute(\'src\',paths.icon)' in HTML
    assert 'function isCompactMobileHeaderViewport()' in HTML
    assert '(max-width:900px) and (orientation: landscape) and (pointer: coarse)' in HTML
    assert 'id="v7-0-30-mobile-landscape-header"' in HTML


def test_b3_import_button_is_on_launchings_page_before_b3_import_manager():
    page = HTML[HTML.index('id="page-lancamentos"'):HTML.index('id="page-', HTML.index('id="page-lancamentos"') + 10)]
    assert 'onclick="openB3Import()">⇧ Importar tabela da B3</button>' in page
    assert page.index('onclick="openB3Import()">⇧ Importar tabela da B3</button>') < page.index('onclick="openB3ImportsManager()">▤ Editar importações da B3</button>')
    assert 'mobile-menu-only-b3-import' not in HTML


def test_positions_bar_is_a_two_color_gradient_with_no_third_segment():
    assert 'linear-gradient(90deg,#20bd82 0%,#20bd82 ${positivePct}%,#f17898 ${positivePct}%,#f17898 100%)' in HTML
    assert 'class="insight-bar-fill"' in HTML
    assert 'class="neutral"' not in HTML
    assert 'neutralPct' not in HTML
