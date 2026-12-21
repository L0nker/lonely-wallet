import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_no_explicit_refresh_or_retry_buttons_remain_anywhere_in_the_interface():
    buttons = re.findall(r"<button\b[^>]*>[\s\S]*?</button>", HTML, flags=re.IGNORECASE)
    for button in buttons:
        assert not re.search(r"atualizar|recarregar|tentar novamente", button, flags=re.IGNORECASE), button

    for control_id in (
        "dashboardDataWaitRetry",
        "assetRankingsRefresh",
        "commoditiesRefreshButton",
        "moedasRefreshButton",
        "indicesRefreshButton",
        "favoriteRefreshQuotes",
        "settingsRefreshButton",
    ):
        assert control_id not in HTML

    for handler in (
        'onclick="loadCorporateEvents()"',
        'onclick="loadManagedUsers()"',
        'onclick="loadAPIUsage()"',
        'onclick="refreshSettingsPage()"',
    ):
        assert handler not in HTML


def test_pull_down_remains_the_manual_page_refresh_mechanism():
    gesture = HTML.split(
        "(function installMobilePullToRefresh(){", 1
    )[1].split("function renderSpecificFields(type){", 1)[0]
    assert "const RELOAD_THRESHOLD=82;" in gesture
    assert "function pageIsAtTop(){" in gesture
    assert "function handleTouchStart(event){" in gesture
    assert "function handleTouchEnd(event){" in gesture
    assert "window.location.reload()" in gesture
