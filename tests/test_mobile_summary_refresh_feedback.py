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


def test_summary_snapshot_is_refreshed_automatically_in_background():
    poller = block_after(
        HTML,
        "async function pollDashboardSnapshotCache(){",
        "function startDashboardSnapshotPolling(){",
    )
    starter = block_after(
        HTML,
        "function startDashboardSnapshotPolling(){",
        "async function startWalletInitialization(){",
    )
    initializer = block_after(
        HTML,
        "async function startWalletInitialization(){",
        "startWalletInitialization();",
    )
    assert "api('/api/dashboard'" in poller
    assert "dashboardSnapshotPollInFlight" in poller
    assert "dashboardFullRefreshInFlight" in poller
    assert "const summaryStillVisible=Boolean(summary&&!summary.classList.contains('hidden'));" in poller
    assert "const proventosStillVisible=Boolean(proventos&&!proventos.classList.contains('hidden'));" in poller
    assert "if(!summaryStillVisible&&!proventosStillVisible)return;" in poller
    assert "dashboardDataRevision" in poller
    assert "render();" in poller
    assert "setInterval(pollDashboardSnapshotCache,15*1000)" in starter
    assert "dashboardQuoteTimestampSignature(latest)" in poller
    assert "dashboardQuoteValueSignature(latest)" in poller
    assert "const quoteValuesChanged=latestQuoteValueSignature!==currentQuoteValueSignature;" in poller
    assert "if(snapshotChanged||quoteValuesChanged){" in poller
    assert "if((snapshotChanged||quoteValuesChanged)&&proventosStillVisible&&typeof renderProventosDashboard==='function'){" in poller
    assert "refreshPortfolioQuoteTooltipHints(latest)" in poller
    assert "function dashboardQuoteValueSignature(payload)" in HTML
    assert "String(item?.preco_atual??'')" in HTML
    assert "String(item?.cotacao_api_consultada||item?.cotacao_origem||'')" in HTML
    assert "quoteUpdatedHint(item.cotacao_api_consultada||item.cotacao_origem,item.cotacao_ultima_consulta)" in HTML
    assert "snapshotChanged" in poller
    assert "pollDashboardSnapshotCache();" in starter
    assert "visibilitychange" in starter
    assert "startDashboardSnapshotPolling();" in initializer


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
