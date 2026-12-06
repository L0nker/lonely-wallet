from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
STYLE_START = HTML.index('<style id="v5-1-mobile-responsive">')
STYLE_END = HTML.index("</style>", STYLE_START)
MOBILE_CSS = HTML[STYLE_START:STYLE_END]


def test_mobile_responsive_layer_covers_phone_and_tablet_breakpoints():
    assert '@media (max-width: 760px)' in MOBILE_CSS
    assert '@media (max-width: 420px)' in MOBILE_CSS
    assert '@media (max-width: 350px)' in MOBILE_CSS
    assert 'min-width: 280px' in MOBILE_CSS
    assert 'min-width: 320px' not in MOBILE_CSS
    assert '@media (min-width: 761px) and (max-width: 1100px)' in MOBILE_CSS


def test_mobile_navigation_is_single_row_and_touch_scrollable():
    assert '.nav {' in MOBILE_CSS
    assert 'flex-wrap: nowrap !important' in MOBILE_CSS
    assert 'overflow-x: auto !important' in MOBILE_CSS
    for page in ('resumo', 'proventos', 'patrimonio', 'lancamentos', 'distribuicao', 'rankings'):
        assert f'data-page="{page}"' in HTML


def test_mobile_tables_keep_readable_columns_inside_horizontal_scrollers():
    assert '.tablewrap:has(> table)' in MOBILE_CSS
    assert 'overflow-x: auto !important' in MOBILE_CSS
    assert 'table-layout: auto !important' in MOBILE_CSS
    assert 'min-width: 930px !important' in MOBILE_CSS
    assert 'min-width: 1120px !important' in MOBILE_CSS


def test_mobile_modal_and_form_controls_are_touch_friendly():
    assert 'min-height: 44px' in MOBILE_CSS
    assert 'max-height: min(calc(var(--lw-mobile-visual-height, 100dvh) - 16px), 900px) !important' in MOBILE_CSS
    assert 'grid-template-columns: minmax(0, 1fr) !important' in MOBILE_CSS
    assert 'env(safe-area-inset-bottom)' in MOBILE_CSS


def test_mobile_styles_preserve_all_application_pages_and_integrations():
    for page in ('page-resumo', 'page-proventos', 'page-patrimonio', 'page-distribuicao', 'page-lancamentos', 'page-rankings', 'page-seguranca'):
        assert f'id="{page}"' in HTML
    assert 'id="apiPluggyGrid"' in HTML
    assert 'id="apiProvidersGrid"' in HTML


def test_release_version_and_financial_cache_contract_are_consistent():
    version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
    assert version
    main = (ROOT / 'app/main.py').read_text(encoding='utf-8')
    assert 'DASHBOARD_CACHE_FORMAT = 29' in main
    compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
    assert f'version: "{version}"' in compose
    assert f'v={version}' in compose


def test_all_mobile_tables_use_labeled_cards_or_internal_wide_scrollers():
    style_start = HTML.index('<style id="v7-0-38-responsive-table-layout">')
    style_end = HTML.index("</style>", style_start)
    responsive_css = HTML[style_start:style_end]

    assert '.tablewrap[data-mobile-table-layout="cards"]' in responsive_css
    assert 'td::before' in responsive_css
    assert 'content: attr(data-label)' in responsive_css
    assert 'td[data-mobile-title]' in responsive_css
    assert '.tablewrap[data-mobile-table-layout="scroll"]' in responsive_css
    assert 'position: sticky !important' in responsive_css
    assert '@media (max-width: 760px)' in responsive_css

    runtime_start = HTML.index('<script id="v7-0-38-responsive-table-layout">')
    runtime_end = HTML.index("</script>", runtime_start)
    runtime = HTML[runtime_start:runtime_end]
    assert "document.querySelectorAll(TABLE_SELECTOR)" in runtime
    assert "table.closest('.tablewrap')" in runtime
    assert "data-mobile-layout',layout" in runtime
    assert "data-mobile-table-layout',layout" in runtime
    assert "headers[column]" in runtime
    assert "MutationObserver" in runtime
    assert "dataColumnCount>=11" in runtime
    assert "proportional-assets-table" in runtime

