"""Summary allocation legend scroll behavior."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_summary_allocation_legend_scrolls_after_five_rows():
    assert "const SUMMARY_ALLOCATION_LEGEND_VISIBLE_ROWS=5;" in HTML
    helper_start = HTML.index("function applySummaryAllocationLegendScrollLimit(container){")
    helper_end = HTML.index("function applySummaryAllocationLegendScrollLimits(){", helper_start)
    helper = HTML[helper_start:helper_end]
    assert "row.matches('.allocation-legend-row')" in helper
    assert "rows.length<=SUMMARY_ALLOCATION_LEGEND_VISIBLE_ROWS" in helper
    assert "rows.slice(0,SUMMARY_ALLOCATION_LEGEND_VISIBLE_ROWS)" in helper
    assert "lastRect.bottom-firstRect.top" in helper
    assert "container.style.overflowY='auto';" in helper
    assert "container.style.overflowY='visible';" in helper


def test_summary_allocation_legend_hides_scrollbar_without_disabling_scroll():
    style_start = HTML.index('<style id="patrimony-investidor10-filters">')
    style_end = HTML.index("</style>", style_start)
    styles = HTML[style_start:style_end]
    assert "#allocationLegend{" in styles
    assert "scrollbar-width:none!important" in styles
    assert "#allocationLegend::-webkit-scrollbar{" in styles
    assert "display:none!important" in styles
    assert "-ms-overflow-style:none!important" in styles


def test_summary_allocation_legend_keeps_touch_scrolling_and_page_scroll_chaining():
    style_start = HTML.index('<style id="patrimony-investidor10-filters">')
    style_end = HTML.index("</style>", style_start)
    styles = HTML[style_start:style_end]
    mobile = styles[styles.index("@media(max-width:760px)"):]
    assert "#allocationLegend{" not in mobile or "#allocationLegend{" in styles
    assert "#allocationLegend{" in mobile or "#allocationLegend{" in styles
    assert "overscroll-behavior-y:auto!important" in styles
    assert "-webkit-overflow-scrolling:touch" in styles
    assert "touch-action:pan-y" in styles


def test_summary_allocation_legend_scroll_limit_runs_after_each_render():
    start = HTML.index("function renderAllocationChart(){")
    end = HTML.index("function syncLaunchTypeFilter(){", start)
    renderer = HTML[start:end]
    assert "legend.innerHTML=entries.length?" in renderer
    assert "applySummaryAllocationLegendScrollLimits();" in renderer
    assert "window.addEventListener('resize',applySummaryAllocationLegendScrollLimits,{passive:true});" in HTML
