from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')
MAIN = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')


def section_after(source, start, end):
    first = source.index(start)
    last = source.index(end, first + len(start))
    return source[first:last]


def test_settings_shortcut_is_adjacent_to_logout_and_has_theme_aware_tooltip():
    header = section_after(HTML, '<header class="top">', '</header>')
    settings = header.index('id="settingsShortcut"')
    logout = header.index('class="ghost logout-top-btn"')
    assert settings < logout
    between = header[settings:logout]
    assert 'data-tooltip="Configurações"' in between
    assert 'onclick="closeMobileHeaderMenu();showPage(\'seguranca\')"' in between
    assert 'cursor:pointer' in HTML[HTML.index('.settings-shortcut-btn{'):HTML.index('.settings-shortcut-btn::after')]
    assert 'cursor:help' not in HTML


def test_mobile_menu_replaces_global_b3_action_with_settings_and_keeps_actions_in_expected_grid():
    header = section_after(HTML, '<header class="top">', '</header>')
    assert 'Importar tabela da B3' not in header
    assert 'id="settingsShortcut"' in header
    styles = section_after(HTML, '<style id="v7-0-31-market-workspace-settings-navigation">', '</style>')
    assert '.topright #favoritesShortcut{grid-column:1!important;grid-row:3!important}' in styles
    assert '.topright #settingsShortcut{grid-column:2!important;grid-row:3!important}' in styles
    assert '.topright>.primary{grid-column:1/-1!important;grid-row:4!important}' in styles
    assert '.topright>.logout-top-btn{grid-column:1/-1!important;grid-row:5!important}' in styles
    launch_start = HTML.index('<section id="page-lancamentos"')
    launch_end = HTML.index('<div class="panel section">', launch_start)
    launchings = HTML[launch_start:launch_end]
    assert launchings.index('onclick="openB3Import()"') < launchings.index('onclick="openB3ImportsManager()"')


def test_apis_are_the_first_section_inside_settings_and_no_separate_page_remains():
    assert 'id="page-apis"' not in HTML
    settings = section_after(HTML, '<section id="page-seguranca"', '</section>')
    assert 'id="settingsApiSection"' in settings
    assert settings.index('id="settingsApiSection"') < settings.index('<h1>Configurações</h1>')
    assert 'id="apiPluggyGrid"' in settings and 'id="apiProvidersGrid"' in settings
    assert "if(name==='seguranca'){loadAPIProviders();loadSecuritySettings();}" in HTML


def test_market_pages_are_tabs_in_requested_order_and_keep_legacy_routes():
    nav = section_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert 'data-page="rankings"' in nav
    assert all(f'data-page="{name}"' not in nav for name in ('commodities', 'moedas', 'indices'))
    tabs = section_after(HTML, '<div class="market-workspace-tabs"', '</div>')
    labels = ['data-market-workspace-tab="rankings"', 'data-market-workspace-tab="commodities"',
              'data-market-workspace-tab="moedas"', 'data-market-workspace-tab="indices"']
    positions = [tabs.index(label) for label in labels]
    assert positions == sorted(positions)
    assert 'id="marketWorkspace-commodities"' in HTML
    assert 'id="marketWorkspace-moedas"' in HTML
    assert 'id="marketWorkspace-indices"' in HTML
    assert "const legacySettingsRoute=['apis','configuracoes'].includes(name)" in HTML
    assert "if(['commodities','moedas','indices'].includes(name))" in HTML
    assert "const legacyPages=new Set(['calculadora','apis','configuracoes','commodities','moedas','indices'])" in HTML
    assert "window.history.replaceState({page:name,market:legacyMarketRoute||''},'',canonicalTarget)" in HTML


def test_favorites_exposes_only_automatic_calculators():
    page = section_after(HTML, '<section id="page-favoritos"', '<section id="page-seguranca"')
    assert 'Calculadoras automáticas' in page
    assert 'id="bazinAutoPanel"' in page and 'id="grahamAutoPanel"' in page
    for retired in ('bazinDividends', 'bazinYield', 'bazinCurrentPrice', 'bazinResult', 'grahamLpa',
                    'grahamVpa', 'grahamCurrentPrice', 'grahamResult', 'valuation-formula',
                    'valuation-input-grid', 'calculateBazin', 'calculateGraham'):
        assert retired not in page and retired not in HTML
    assert 'value="6" oninput="syncBazinAutoYield()"' in page
    assert "valuationInputNumber('bazinAutoYield')" in HTML
    assert 'Math.sqrt(22.5*lpa*vpa)' in HTML
    assert 'openFavoriteAssetInCalculator' in HTML


def test_legacy_navigation_resolves_to_the_new_workspaces_on_direct_load():
    assert "if(initialPage&&(document.getElementById('page-'+initialPage)||legacyPages.has(initialPage)))showPage(initialPage,'none')" in HTML
    assert "if(name==='apis')" not in HTML
    assert "if(name==='configuracoes')" not in HTML
