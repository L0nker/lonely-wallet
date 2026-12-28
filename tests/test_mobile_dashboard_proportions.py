from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
STYLE_START = HTML.index('<style id="v6-1-48-mobile-proportional-layout">')
STYLE_END = HTML.index("</style>", STYLE_START)
MOBILE_CSS = HTML[STYLE_START:STYLE_END]


def test_mobile_layout_has_a_final_authoritative_responsive_layer():
    assert HTML.index('id="v6-1-48-mobile-proportional-layout"') > HTML.index('id="v6-1-47') if 'id="v6-1-47' in HTML else True
    assert "@media (max-width: 760px)" in MOBILE_CSS
    assert "@media (max-width: 560px)" in MOBILE_CSS
    assert "@media (max-width: 380px)" in MOBILE_CSS
    assert "@media (max-width: 320px)" in MOBILE_CSS


def test_dashboard_cards_and_charts_use_proportional_mobile_grids():
    assert ".summary-investor10, .stats" in MOBILE_CSS
    assert "repeat(2, minmax(0, 1fr))" in MOBILE_CSS
    assert ".charts, .prov-charts, .distribution-layout" in MOBILE_CSS
    assert "grid-template-columns: minmax(0, 1fr) !important" in MOBILE_CSS
    assert ".position-insights" in MOBILE_CSS
    assert ".insight-ranking-split" in MOBILE_CSS


def test_mobile_page_overflow_is_contained_inside_table_scrollers():
    assert "overflow-x: hidden !important" in MOBILE_CSS
    assert ".tablewrap, .asset-category .tablewrap" in MOBILE_CSS
    assert "overflow-x: auto !important" in MOBILE_CSS
    assert "min-width: 1050px !important" in MOBILE_CSS
    assert ".asset-category .data.proportional-assets-table" in MOBILE_CSS


def test_mobile_header_forms_and_modals_have_safe_minimum_dimensions():
    assert ".topright" in MOBILE_CSS
    assert "min-height: 42px" in MOBILE_CSS
    assert "grid-template-columns: minmax(0, 1fr) !important" in MOBILE_CSS
    assert "--lw-mobile-visual-height" in MOBILE_CSS
    assert "env(safe-area-inset-bottom)" in MOBILE_CSS


def test_readme_stays_version_neutral_and_release_specific():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Versão 6.1.48" not in readme
    assert "Lonely Wallet v6.1.48" not in readme
    assert "Destaques da versão" not in readme


def test_tablet_header_reflows_before_brand_and_actions_can_collide():
    assert '@media (min-width: 761px) and (max-width: 1359px)' in HTML
    assert '.top {' in MOBILE_CSS or 'tablet header: brand and actions' in HTML
    assert 'grid-template-columns: 36px 36px minmax(0, 1fr) minmax(0, 1fr) minmax(68px, auto)' in HTML
    assert '.topright > .utility-btn' in HTML
    assert '.topright > .logout-top-btn' in HTML


def test_fluid_viewport_layer_uses_content_width_to_choose_layout():
    assert 'id="v6-1-48-fluid-viewport-refinements"' in HTML
    assert '@media (min-width: 520px) and (max-width: 760px)' in HTML
    assert '@media (min-width: 861px) and (max-width: 1359px)' in HTML
    assert 'grid-template-columns: minmax(0, 1.35fr) minmax(0, 1fr) !important' in HTML
    assert 'clamp(9px, 3vw, 12px)' in HTML
    assert '.position-insights > .insight-card:nth-child(1)' in HTML



def test_mobile_patrimony_consolidation_keeps_allocation_bars_on_the_same_row():
    style_start = HTML.index('<style id="v7-0-37-mobile-patrimony-overview-inline-bars">')
    style_end = HTML.index("</style>", style_start)
    patrimony_mobile_css = HTML[style_start:style_end]

    assert "grid-template-columns: minmax(0, 1fr) auto !important" in patrimony_mobile_css
    assert "grid-template-rows: auto auto !important" in patrimony_mobile_css
    assert "#allocationList .patrimony-class-row > .bar" in patrimony_mobile_css
    assert "grid-column: 1 / -1 !important" in patrimony_mobile_css
    assert "grid-row: 2 !important" in patrimony_mobile_css
    assert "white-space: nowrap !important" in patrimony_mobile_css



def test_mobile_patrimony_consolidation_keeps_inline_bar_on_narrow_phones():
    style_start = HTML.index('<style id="v7-0-37-mobile-patrimony-overview-inline-bars">')
    style_end = HTML.index("</style>", style_start)
    patrimony_mobile_css = HTML[style_start:style_end]
    compact_start = patrimony_mobile_css.index("@media (max-width: 360px)")
    compact_css = patrimony_mobile_css[compact_start:]

    assert "grid-template-columns: minmax(0, 1fr) auto !important" in compact_css
    assert "column-gap: 6px !important" in compact_css
    assert "font-size: 10px !important" in compact_css
