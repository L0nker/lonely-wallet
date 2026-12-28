from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_mobile_header_has_three_dot_list_menu_and_six_actions_without_global_b3_import():
    header = HTML[HTML.index('<header class="top"'):HTML.index('</header>', HTML.index('<header class="top"'))]
    assert header.index('id="mobileHeaderMenuToggle"') < header.index('class="brand-logo"')
    assert 'aria-controls="topActions"' in header
    assert 'id="topActions"' in header
    for action in (
        'togglePrivacy()', 'toggleTheme()', "showPage('favoritos')",
        "showPage('seguranca')", "openModal('op')", 'securityLogout()'
    ):
        assert action in header
        # The menu persists after actions; only its toggle closes or reopens it.
        assert 'closeMobileHeaderMenu();' + action not in header
    assert 'openB3Import()' not in header
    assert 'data-app-tooltip="Configurações"' in header
    launch_start = HTML.index('<section id="page-lancamentos"')
    launch_end = HTML.index('</section>', launch_start)
    launch = HTML[launch_start:launch_end]
    assert 'openB3Import()' not in launch
    assert 'openB3ImportsManager()' not in launch


def test_mobile_menu_starts_hidden_and_opens_as_grid():
    assert 'function toggleMobileHeaderMenu()' in HTML
    assert 'function closeMobileHeaderMenu()' in HTML
    css_start = HTML.index('<style id="v7-0-29-mobile-actions-menu-and-centered-position-modals">')
    css_end = HTML.index('</style>', css_start)
    css = HTML[css_start:css_end]
    assert '.topright{display:none!important}' in css
    assert '.top.mobile-header-menu-open .topright{display:grid!important}' in css
    assert '.mobile-header-menu-toggle{display:inline-grid!important' in css


def test_positions_and_opportunities_modals_are_centered_on_mobile():
    css_start = HTML.index('<style id="v7-0-29-mobile-actions-menu-and-centered-position-modals">')
    css_end = HTML.index('</style>', css_start)
    css = HTML[css_start:css_end]
    assert '#profitPositionsBack.modalback,#opportunityBack.modalback' in css
    assert 'align-items:center!important' in css
    assert 'justify-content:center!important' in css
    assert '#profitPositionsBack>.modal,#opportunityBack>.modal' in css
    assert 'margin:auto!important' in css


def test_no_neutral_tab_and_nonpositive_returns_are_grouped_as_losses():
    assert 'id="profitNeutralTab"' not in HTML
    assert 'Sem variação •</button>' not in HTML
    start = HTML.index('function getProfitPositionRows(){')
    end = HTML.index('function renderProfitPositionsModal()', start)
    helper = HTML[start:end]
    assert "if(profitPositionsFilter==='lucro')return value>0.000001;" in helper
    assert 'return value<=0.000001;' in helper
    assert '.position-insights .insight-profit-counts{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;' in HTML
    assert "profitPositionsFilter==='lucro'?'Posições no lucro':'Posições no prejuízo'" in HTML
    assert 'const losers=negativeRows+unchanged;' in HTML
    assert 'openProfitPositionsModal(\'neutro\')' not in HTML
