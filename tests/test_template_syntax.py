from pathlib import Path

from jinja2 import Environment


ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"


def test_auth_template_parses_as_valid_jinja():
    source = (TEMPLATES / "auth.html").read_text(encoding="utf-8")
    Environment().parse(source)


def test_main_template_parses_as_valid_jinja():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    Environment().parse(source)


def test_summary_no_longer_exposes_a_manual_update_control():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    start = source.index('<section id="page-resumo"')
    end = source.index('<section id="page-proventos"', start)
    summary = source[start:end]
    assert "summary-refresh-button" not in summary
    assert 'onclick="refresh()"' not in summary


def test_automatic_summary_cache_polling_is_registered_after_initial_load():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    assert "function startDashboardSnapshotPolling()" in source
    assert "dashboardQuoteTimestampSignature" in source
    assert "data-quote-ticker=" in source
    assert "setInterval(pollDashboardSnapshotCache,15*1000)" in source
    initializer = source[source.index("async function startWalletInitialization()"):source.index("startWalletInitialization();")]
    assert "api('/api/dashboard'" in initializer
    assert "cached.cache_info?.cached" in initializer
    assert "if(!loadedPersistedSnapshot)await refresh();" in initializer
    assert "startDashboardSnapshotPolling();" in initializer
