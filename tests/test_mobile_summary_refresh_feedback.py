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


def test_page_reload_uses_the_ten_minute_server_cache_without_background_quote_refresh():
    refresh = block_after(
        HTML,
        "async function refresh(){",
        "function categoryKeyFromName",
    )
    assert "api('/api/dashboard'" in refresh
    assert "refreshDashboardInBackground(" not in refresh
    assert "render();" in refresh
    assert "finishInitialDashboardLoading();" in refresh


def test_dashboard_refresh_is_synchronous_and_only_triggered_by_page_load():
    refresh = block_after(
        HTML,
        "async function refresh(){",
        "function categoryKeyFromName",
    )
    assert "refreshDashboardInBackground(" not in refresh
    assert "await api('/api/dashboard'" in refresh


def test_returning_to_summary_page_checks_the_persistent_quote_cache():
    navigation = block_after(
        HTML,
        "function showPage(name,historyMode='push',requestedMarketTab=null){",
        "document.getElementById('nav').addEventListener('click'",
    )
    assert "if(name==='resumo'&&previousPage&&previousPage!==targetPage)refresh();" in navigation


def test_quote_tooltip_shows_only_date_and_minute_without_provider_names():
    hint = block_after(
        HTML,
        "function quoteUpdatedHint(fetchedAt){",
        "function variationMoneyHint",
    )
    assert "function quoteUpdatedHint(fetchedAt)" in hint
    assert "hour:'2-digit',minute:'2-digit'" in hint
    assert "second:" not in hint
    assert "apiName" not in hint
    assert "Dados B3" not in hint
    assert "Bolsai" not in hint
    assert "quoteTooltipHint(i)" in HTML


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



def test_refresh_error_overlay_has_no_manual_retry_and_accepts_pull_to_refresh():
    assert 'id="dashboardDataWaitRetry"' not in HTML
    assert "dashboardDataWaitRetry" not in HTML
    assert "Tentar novamente</button>" not in HTML
    guard = block_after(
        HTML,
        "function shouldIgnorePullRefresh(target){",
        "function moveIndicator(distance){",
    )
    assert "dashboard-wait-lock" not in guard
    assert "if(document.body.classList.contains('lw-main-modal-open'))return true;" in guard
