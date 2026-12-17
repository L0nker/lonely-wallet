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
    assert "api('/api/dashboard?full=1'" in background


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
    assert "rawProvider.replace(/^Dados B3\\s*·\\s*fechamento diário$/i,'Dados B3')" in hint
