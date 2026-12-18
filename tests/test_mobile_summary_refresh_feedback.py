from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_summary_has_no_manual_refresh_button_or_handler():
    summary = block_after(HTML, '<section id="page-resumo"', '<section id="page-proventos"')
    assert "summary-refresh-button" not in summary
    assert 'onclick="refresh()"' not in summary
    assert 'onclick="refreshManually()"' not in summary


def test_summary_refreshes_only_when_the_page_is_loaded_or_reloaded():
    initializer = block_after(
        HTML,
        "async function startWalletInitialization(){",
        "startWalletInitialization();",
    )
    assert "await refresh();" in initializer
    assert "startDashboardSnapshotPolling" not in HTML
    assert "pollDashboardSnapshotCache" not in HTML
    assert "dashboardSnapshotPollTimer" not in HTML
    assert "setInterval(" not in initializer


def test_page_reload_triggers_one_full_refresh_using_the_cached_snapshot_first():
    refresh = block_after(
        HTML,
        "async function refresh(){",
        "function categoryKeyFromName",
    )
    background = block_after(
        HTML,
        "async function refreshDashboardInBackground(showWait=true){",
        "function showChartEmptyState",
    )
    assert "api('/api/dashboard'" in refresh
    assert "refreshDashboardInBackground(false)" in refresh
    assert "refreshDashboardInBackground(true)" in refresh
    assert "api('/api/dashboard?full=1&refresh_quotes=0'" in background


def test_summary_still_loads_cached_snapshot_then_runs_full_refresh_in_background():
    refresh = block_after(
        HTML,
        "async function refresh(){",
        "function categoryKeyFromName",
    )
    assert "api('/api/dashboard'" in refresh
    assert "refreshDashboardInBackground(false)" in refresh
    assert "refreshDashboardInBackground(true)" in refresh


def test_dados_b3_tooltip_uses_short_provider_name_even_for_legacy_cached_quotes():
    hint = block_after(
        HTML,
        "function quoteUpdatedHint(apiName,fetchedAt){",
        "function variationMoneyHint",
    )
    assert r".replace(/^Dados B3\s*·\s*fechamento diário$/i,'Dados B3')" in hint


def test_bolsai_daily_close_tooltip_uses_only_provider_name():
    hint = block_after(
        HTML,
        "function quoteUpdatedHint(apiName,fetchedAt){",
        "function variationMoneyHint",
    )
    assert r"replace(/^Bolsai\s*·\s*fechamento diário$/i,'Bolsai')" in hint


def test_mobile_pull_down_at_page_top_reloads_only_after_release_threshold():
    gesture = block_after(
        HTML,
        "(function installMobilePullToRefresh(){",
        "function renderSpecificFields(type){",
    )
    assert "const RELOAD_THRESHOLD=82;" in gesture
    assert "function pageIsAtTop(){" in gesture
    assert "if(!isMobileViewport()||event.touches.length!==1||!pageIsAtTop()||" in gesture
    assert "if(event.cancelable)event.preventDefault();" in gesture
    assert "const shouldReload=pulling&&distance>=RELOAD_THRESHOLD&&isMobileViewport();" in gesture
    assert "window.location.reload()" in gesture
    assert "hasNestedVerticalScroller(target)" in gesture
    assert "document.addEventListener('touchmove',handleTouchMove,{passive:false,capture:true});" in gesture
    assert "label.textContent=distance>=RELOAD_THRESHOLD?'Solte para atualizar':'Puxe para atualizar';" in gesture
