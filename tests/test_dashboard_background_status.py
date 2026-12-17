"""The dashboard cache status is visible only while a background refresh is running."""
from pathlib import Path

HTML = (
    Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html"
).read_text(encoding="utf-8")


def _function(start, end):
    return HTML[HTML.index(start):HTML.index(end, HTML.index(start))]


def test_background_refresh_shows_only_the_transient_status_and_clears_it():
    refresh = _function(
        "async function refreshDashboardInBackground(showWait=true){",
        "function showChartEmptyState("
    )
    assert "updated.textContent='Atualizando em segundo plano';" in refresh
    assert "updated.textContent='';" in refresh
    assert "Atualizando dados em segundo plano" not in refresh
    assert "Atualizado " not in refresh
    assert "Falha ao atualizar" not in refresh


def test_cached_snapshot_does_not_leave_a_permanent_cache_legend():
    initializer = _function(
        "async function startWalletInitialization(){",
        "// Preferências locais: tema claro/escuro"
    )
    assert "await refresh();" in initializer
    assert "Cache local" not in initializer
    assert "startDashboardSnapshotPolling" not in initializer
    assert "savedAt" not in initializer
    assert "atualização automática em segundo plano" not in initializer


def test_idle_and_retry_states_do_not_leave_status_text_in_the_header():
    retry = _function(
        "function scheduleDashboardFullRetry(showWait=true){",
        "function startPerformanceHistoryPolling("
    )
    assert "updated.textContent='';" in retry
    assert "Atualização pendente" not in retry
    assert "Falha ao atualizar" not in retry
    assert "Atualizado automaticamente às " not in HTML
    assert "Cache local · " not in HTML
    assert '<span id="updated" class="mini"></span>' in HTML
