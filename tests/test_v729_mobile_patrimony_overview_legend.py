from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
STYLE_ID = 'v7-0-37-mobile-patrimony-overview-inline-bars'


def responsive_style() -> str:
    start = HTML.index(f'<style id="{STYLE_ID}">')
    end = HTML.index("</style>", start)
    return HTML[start:end]


def test_mobile_patrimony_legend_aligns_name_value_and_full_width_bar():
    css = responsive_style()
    assert "@media (max-width: 760px)" in css
    assert "#allocationList .patrimony-class-row" in css
    assert "grid-template-columns: minmax(0, 1fr) auto !important" in css
    assert "grid-template-rows: auto auto !important" in css
    assert "grid-column: 1 / -1 !important" in css
    assert "grid-row: 2 !important" in css
    assert "white-space: nowrap !important" in css


def test_patrimony_legend_value_cannot_overlap_name_or_bar():
    css = responsive_style()
    assert "grid-column: 2 !important" in css
    assert "grid-row: 1 !important" in css
    assert "white-space: nowrap !important" in css
    assert "overflow-wrap: normal !important" in css
    assert "justify-self: end !important" in css
    assert "max-width: 100% !important" in css
    assert "width: 100% !important" in css


def test_very_narrow_mobile_has_a_compact_value_column():
    css = responsive_style()
    narrow = css[css.index("@media (max-width: 360px)"):]
    assert "grid-template-columns: minmax(0, 1fr) auto !important" in narrow
    assert "column-gap: 6px !important" in narrow
    assert "font-size: 10px !important" in narrow


def test_desktop_patrimony_legend_base_grid_is_unchanged():
    base_start = HTML.index(".patrimony-class-row{")
    base_end = HTML.index(".patrimony-class-row:last-child", base_start)
    base = HTML[base_start:base_end]
    assert "grid-template-columns:minmax(130px,1fr) auto minmax(90px,150px)" in base

def test_mobile_patrimony_class_glyph_is_centered_inside_its_icon_box():
    css = responsive_style()
    assert "#allocationList .patrimony-class-name .patrimony-class-icon" in css
    assert "display: flex !important" in css
    assert "align-items: center !important" in css
    assert "justify-content: center !important" in css
    assert "text-align: center !important" in css
    assert "line-height: 1 !important" in css

def test_mobile_overview_filters_share_three_equal_columns():
    css = HTML[HTML.index('<style id="patrimony-investidor10-filters">'):HTML.index("</style>", HTML.index('<style id="patrimony-investidor10-filters">'))]
    assert ".patrimony-overview-head .patrimony-filter-switch," in css
    assert ".patrimony-category-head .patrimony-filter-switch{" in css
    assert "grid-template-columns:repeat(3,minmax(0,1fr))!important" in css


def test_mobile_overview_and_category_filter_buttons_are_centered_and_wrap_long_labels():
    css = HTML[HTML.index('<style id="patrimony-investidor10-filters">'):HTML.index("</style>", HTML.index('<style id="patrimony-investidor10-filters">'))]
    assert ".patrimony-overview-head .patrimony-filter-switch .patrimony-filter-button," in css
    assert ".patrimony-category-head .patrimony-filter-switch .patrimony-filter-button{" in css
    assert "justify-content:center" in css
    assert "text-align:center" in css
    assert "white-space:normal!important" in css
    assert "overflow-wrap:anywhere" in css
    assert "min-height:36px" in css


def test_overview_filter_host_does_not_nest_a_second_switch_container():
    overview_host = 'id="patrimonyOverviewFilters" class="patrimony-overview-filter-host"'
    nested_host = 'id="patrimonyOverviewFilters" class="patrimony-filter-switch"'
    assert overview_host in HTML
    assert nested_host not in HTML
    assert 'return \'<div class="patrimony-filter-switch" role="group"' in HTML

def test_mobile_overview_asset_labels_keep_icon_and_ticker_inline():
    css = responsive_style()
    assert "#allocationList .patrimony-class-name > span:not(.asset-inline-label)" in css
    assert "#allocationList .patrimony-class-name > span {" not in css
    assert ".asset-inline-label{display:inline-flex;align-items:center" in HTML

def test_mobile_overview_class_icon_is_not_overridden_by_label_truncation_rule():
    css = responsive_style()
    assert "#allocationList .patrimony-class-name .patrimony-class-icon" in css
    assert "#allocationList .patrimony-class-name > span:not(.asset-inline-label):not(.patrimony-class-icon)" in css

def test_mobile_overview_filter_host_uses_full_width_with_symmetric_margins():
    css = HTML[HTML.index('<style id="patrimony-investidor10-filters">'):HTML.index("</style>", HTML.index('<style id="patrimony-investidor10-filters">'))]
    assert ".patrimony-overview-head .patrimony-overview-filter-host{" in css
    assert "flex:0 0 100%!important" in css
    assert "width:100%!important" in css
    assert "max-width:100%!important" in css


def test_mobile_legend_scroll_chains_to_the_page_at_scroll_boundary():
    css = HTML[HTML.index('<style id="patrimony-investidor10-filters">'):HTML.index("</style>", HTML.index('<style id="patrimony-investidor10-filters">'))]
    assert "@media(max-width:760px)" in css
    assert "overscroll-behavior-y:auto!important" in css
    assert "-webkit-overflow-scrolling:touch" in css
    assert "touch-action:pan-y" in css

