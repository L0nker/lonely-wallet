"""Header shortcut removal and responsive logout-button color contract."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_investidor10_header_shortcut_is_removed():
    assert '<a class="investidor10-link"' not in HTML
    # Asset-level Investidor10 references and valuation integrations remain intact.
    assert "investidor10AssetUrl" in HTML
    assert "investidor10Market" not in HTML


def test_logout_button_uses_sampled_burgundy_on_desktop_and_mobile():
    assert '<button class="ghost logout-top-btn"' in HTML
    assert '.top .topright > .logout-top-btn{' in HTML
    assert 'background:#852D43!important;' in HTML
    assert 'border-color:#852D43!important;' in HTML
    assert 'color:#FFFFFF!important;' in HTML
    assert '.top .topright > .logout-top-btn:hover:not(:disabled)' in HTML
    # The final override is not scoped to a media query, so desktop and mobile share it.
    style = HTML.split('<style id="header-logout-color-theme">', 1)[1].split("</style>", 1)[0]
    assert '@media' not in style
