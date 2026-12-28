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


def test_summary_refresh_is_triggered_once_by_page_load_and_has_no_periodic_poller():
    source = (TEMPLATES / "index.html").read_text(encoding="utf-8")
    assert "pollDashboardSnapshotCache" not in source
    assert "startDashboardSnapshotPolling" not in source
    assert "dashboardSnapshotPollTimer" not in source
    initializer = source[
        source.index("async function startWalletInitialization()"):
        source.index("startWalletInitialization();")
    ]
    assert "await detectDashboardBoot();" in initializer
    assert "await refresh();" in initializer
