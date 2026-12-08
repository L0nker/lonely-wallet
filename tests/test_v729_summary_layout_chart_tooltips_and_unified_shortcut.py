from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_top_summary_cards_share_equal_top_and_bottom_padding():
    block = HTML.split('<style id="v7-0-29-summary-top-cards-balanced-spacing">', 1)[1].split("</style>", 1)[0]
    assert ".summary-investor10>.stat" in block
    assert "padding-top:18px!important" in block
    assert "padding-bottom:18px!important" in block
    assert ".top-dividend-payers-card .insight-recent-list" in block
    assert "justify-content:space-evenly!important" in block


def test_donut_charts_use_body_level_tooltips_and_keep_chart_callbacks():
    assert "function renderFloatingDoughnutTooltip(context)" in HTML
    assert "position:fixed!important;z-index:2147483600!important" in HTML
    assert "node.hidden=false" in HTML
    assert "node.style.left=" in HTML and "node.style.top=" in HTML
    chart_start = HTML.index("function chart(id,type,data,options={})")
    chart_end = HTML.index("function stat(", chart_start)
    chart_factory = HTML[chart_start:chart_end]
    assert "type==='doughnut'||type==='pie'" in chart_factory
    assert "enabled:false,external:renderFloatingDoughnutTooltip" in chart_factory
    launch_start = HTML.index("launchDistributionChart=new Chart")
    launch_end = HTML.index("function openLaunchDistribution", launch_start)
    assert "external:renderFloatingDoughnutTooltip" in HTML[launch_start:launch_end]


def test_all_circle_chart_construction_paths_are_covered():
    # App-created donut charts use the common chart() factory; the only direct Chart
    # construction for a doughnut is the launch distribution modal and uses the same hook.
    assert "chart('allocationChart','doughnut'" in HTML
    assert "patrimonyDoughnut('patrimonyChart',actualTop,'value')" in HTML
    assert "chart('patrimonyChart','doughnut'" in HTML
    assert "chart(canvasId,'doughnut'" in HTML
    assert "chart('provDistributionChart','doughnut'" in HTML
    assert "chart('provDistributionDetailChart','doughnut'" in HTML
    assert "chart('targetAllocationChart','doughnut'" in HTML
    assert "launchDistributionChart=new Chart(canvas,{type:'doughnut'" in HTML


def test_one_fused_favorites_calculator_shortcut_remains_in_header():
    header = HTML.split('id="topActions">', 1)[1].split("</div></header>", 1)[0]
    assert header.count('class="utility-btn page-shortcut-btn') == 2
    assert header.count('id="favoritesShortcut"') == 1
    assert header.count('id="settingsShortcut"') == 1
    assert 'id="favoritesShortcut"' in header
    assert 'favorites-calculator-shortcut' in header
    assert 'Abrir Favoritos e Calculadora' in header
    assert 'id="calculatorShortcut"' not in HTML
    assert "function openCalculatorInFavorites(" in HTML
    assert "onclick=\"showPage('favoritos')\"" in header


def test_recent_launch_metrics_move_to_date_tooltip_with_default_cursor():
    block = HTML.split('<style id="v7-0-29-recent-assets-date-tooltip">', 1)[1].split("</style>", 1)[0]
    assert "grid-template-columns:minmax(0,1fr) max-content!important" in block
    assert "cursor:default!important" in block
    assert 'data-app-tooltip="${recentTooltipLabel(asset)}"' in HTML
    assert 'class="insight-recent-date-tooltip" tabindex="0"' in HTML


def test_offline_chart_fallback_honors_external_tooltip_renderer():
    fallback = (ROOT / "app/static/vendor/chart-fallback.js").read_text(encoding="utf-8")
    assert "Chart.prototype._hideExternalTooltip" in fallback
    assert "typeof tooltipOptions.external === 'function'" in fallback
    assert "tooltipOptions.external({" in fallback
    assert "caretX: clientX - rect.left" in fallback
    assert "caretY: clientY - rect.top" in fallback
