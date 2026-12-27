from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_startup_loader_covers_the_webview_until_dashboard_is_ready():
    style = HTML.split('id="v7-0-37-android-startup-dashboard-ready-gate"', 1)[1].split("</style>", 1)[0]
    assert "#loadingScreen{" in style
    assert "position:fixed!important" in style
    assert "inset:0!important" in style
    assert "z-index:5000!important" in style
    assert "min-height:100dvh!important" in style
    assert "background:var(--bg)!important" in style


def test_startup_loader_uses_project_brand_and_loading_indicator():
    style = HTML.split('id="v7-0-37-android-startup-dashboard-ready-gate"', 1)[1].split("</style>", 1)[0]
    assert "#loadingScreen .loading-spinner{" in style
    assert "#loadingScreen .loading-label{" in style
    assert "loading-logo" not in style
    assert "loadingBar 1.15s" in style
    assert "loadingBar 1.15s" in style


def test_startup_loader_is_dismissed_only_after_dashboard_render():
    assert "function finishInitialDashboardLoading()" in HTML
    assert "if(!loader||loader.classList.contains('done')||!dashboardPayloadReady(state))return;" in HTML
    assert "render();\n   startProventosSyncPolling(" in HTML
    assert "applyPositionColumnPrefs();\n   hideDashboardDataWait();\n   finishInitialDashboardLoading();" in HTML
    refresh_start = HTML.index("async function refresh(){")
    refresh_end = HTML.index("function categoryKeyFromName", refresh_start)
    refresh = HTML[refresh_start:refresh_end]
    assert refresh.index("render();") < refresh.index("hideDashboardDataWait();")
    assert "hideDashboardDataWait();\n   finishInitialDashboardLoading();" in refresh
    assert "refreshDashboardInBackground(" not in HTML


def test_refresh_finally_does_not_hide_loader_before_dashboard_ready():
    refresh_start = HTML.index("async function refresh(){")
    refresh_end = HTML.index("function categoryKeyFromName", refresh_start)
    refresh = HTML[refresh_start:refresh_end]
    assert "finally{\n   const loader=document.getElementById('loadingScreen')" not in refresh
    assert "loader.classList.add('done')" not in refresh


def test_terminal_loading_error_releases_retry_ui_and_respects_reduced_motion():
    assert "function releaseInitialDashboardLoadingForRecovery()" in HTML
    assert "releaseInitialDashboardLoadingForRecovery();" in HTML
    assert "@media(prefers-reduced-motion:reduce)" in HTML
    assert "transition:none!important" in HTML


def test_startup_loader_gate_css_is_available_before_document_body():
    head, body = HTML.split("</head>", 1)
    gate_id = 'id="v7-0-37-android-startup-dashboard-ready-gate"'
    assert gate_id in head
    assert gate_id not in body
    assert body.index('<div id="loadingScreen"') < body.index('<header class="top">')
