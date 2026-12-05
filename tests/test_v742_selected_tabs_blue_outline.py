from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_selected_market_and_ranking_tabs_use_blue_outline_style():
    css = HTML.split(
        '<style id="v7-0-37-selected-tabs-blue-outline">',
        1,
    )[1].split("</style>", 1)[0]

    for selector in (
        ".market-hub-tab.active",
        ".asset-rankings-toolbar button.active",
    ):
        assert selector in css

    assert "background:#222631!important" in css
    assert "border-color:var(--blue)!important" in css
    assert "color:var(--blue)!important" in css
    assert "box-shadow:0 0 0 1px" in css


def test_selected_market_and_ranking_tabs_keep_light_theme_support():
    css = HTML.split(
        '<style id="v7-0-37-selected-tabs-blue-outline">',
        1,
    )[1].split("</style>", 1)[0]
    assert "body.light-theme .market-hub-tab.active" in css
    assert "body.light-theme .asset-rankings-toolbar button.active" in css
    assert "border-color:#2478d4!important" in css
    assert "color:#2478d4!important" in css


def test_selected_tab_icons_follow_blue_current_color():
    css = HTML.split(
        '<style id="v7-0-37-selected-tabs-blue-outline">',
        1,
    )[1].split("</style>", 1)[0]
    assert ".market-hub-tab.active .market-hub-tab-icon" in css
    assert "stroke:currentColor!important" in css
