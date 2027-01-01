import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_settings_page_contains_apis_first_then_account_settings():
    page = block_after(HTML, '<section id="page-seguranca"', '</section>')
    assert 'id="settingsApiSection"' in page
    assert 'id="apiPluggyGrid"' in page and 'id="apiProvidersGrid"' in page
    assert page.index('id="settingsApiSection"') < page.index('security-panel')
    assert 'id="page-apis"' not in HTML
    assert "if(name==='seguranca'){loadAPIProviders();loadSecuritySettings();}" in HTML


def test_market_hub_contains_market_panels_in_requested_order():
    page = block_after(HTML, '<section id="page-rankings"', '<section id="page-lancamentos"')
    markers = ['data-market-hub-tab="rankings"', 'data-market-hub-tab="commodities"',
               'data-market-hub-tab="moedas"', 'data-market-hub-tab="indices"']
    positions = [page.index(marker) for marker in markers]
    assert positions == sorted(positions)
    panels = ['data-market-hub-panel="rankings"', 'data-market-hub-panel="commodities"',
              'data-market-hub-panel="moedas"', 'data-market-hub-panel="indices"']
    panel_positions = [page.index(marker) for marker in panels]
    assert panel_positions == sorted(panel_positions)
    assert 'function selectMarketHubTab(' in HTML
    assert "const legacyMarketPageTabs={commodities:'commodities',moedas:'moedas',indices:'indices'}" in HTML


def test_mobile_and_desktop_settings_shortcuts_and_removed_b3_import_controls():
    header = block_after(HTML, '<header class="top">', '</header>')
    assert 'id="settingsShortcut"' in header
    assert 'data-app-tooltip="Configurações"' in header
    assert header.index('id="settingsShortcut"') < header.index('logout-top-btn')
    assert 'mobile-menu-only-b3-import' not in header
    assert '.topright #settingsShortcut{grid-column:2!important;grid-row:3!important}' in HTML
    launchings = block_after(HTML, '<section id="page-lancamentos"', '<section id="page-favoritos"')
    assert 'onclick="exportOperations()"' in launchings
    for removed in ('openB3Import()', 'openB3ImportsManager()',
                    'Importar tabela da B3', 'Editar importações da B3'):
        assert removed not in launchings
def test_automatic_only_calculators_have_no_manual_form_ids_or_functions():
    page = block_after(HTML, '<div id="favoritesCalculatorSection"', '<section id="page-seguranca"')
    assert 'id="bazinAutoPanel"' in page and 'id="grahamAutoPanel"' in page
    for manual in ('bazinDividends','bazinYield','bazinCurrentPrice','grahamLpa','grahamVpa','grahamCurrentPrice'):
        assert f'id="{manual}"' not in HTML
    assert 'function calculateBazin(){' not in HTML
    assert 'function calculateGraham(){' not in HTML
    assert 'value="6"' in page and "calculatorInputNumber('bazinAutoYield')" in HTML


def test_all_select_filters_and_sort_controls_share_theme_tokens():
    enhancer = block_after(HTML, "function enhance(select){", "function scan(){")
    assert "select.closest('.toolbar,.panelhead,.field,.filters,.filter-row,.filter-bar,.filter-group,.market-overview-toolbar,.asset-rankings-toolbar,.operation-manager-filters,.favorites-search-grid,.distribution-add,.return-investor-filters')" in enhancer
    theme = block_after(HTML, '<style id="v7-0-31-global-filter-theme">', '</style>')
    for token in ('var(--panel2)', 'var(--text)', 'var(--line)', 'var(--blue)', 'body.light-theme', '.lw-select-menu', '.lw-select-option', '.market-overview-toolbar'):
        assert token in theme or token in HTML
    for select_id in ('commoditiesSort','moedasSort','indicesSort'):
        assert f'id="{select_id}"' in HTML
    for select_id in ('commoditiesSort','moedasSort','indicesSort'):
        assert f'<label class="mini" for="{select_id}">Ordenar por</label>' not in HTML
    assert '.market-overview-toolbar>label[for$="Sort"]' not in HTML


def test_release_metadata_matches_new_version():
    version = (ROOT/'VERSION').read_text(encoding='utf-8').strip()
    compose = (ROOT/'docker-compose.yml').read_text(encoding='utf-8')
    chart = json.loads((ROOT/'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert version == CURRENT_VERSION
    assert f'version: "{version}"' in compose
    assert compose.count(f'v={version}') == 2
    assert chart['application_version'] == version


def test_custom_select_menu_keeps_touch_scroll_open_on_mobile_and_android():
    menu = block_after(HTML, ".lw-select-menu{", ".lw-select-option{")
    assert "-webkit-overflow-scrolling:touch" in menu
    assert "overscroll-behavior:contain" in menu
    assert "touch-action:pan-y" in menu
    handler = block_after(HTML, "function handleSelectScroll(event){",
                          "window.addEventListener('scroll',handleSelectScroll,true);")
    assert "event.target===openMenu.menu" in handler
    assert "openMenu.menu.contains(event.target)" in handler
    assert "closeMenu();" in handler
    assert "window.addEventListener('scroll',closeMenu,true)" not in HTML
