from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_market_hub_tabs_match_standard_project_button_theme():
    tabs = block_after(HTML, '<div class="market-hub-tabs"', '</div>')
    for name in ("rankings", "commodities", "moedas", "indices"):
        assert f'data-market-hub-tab="{name}"' in tabs

    css = block_after(
        HTML,
        '<style id="v7-0-37-market-hub-standard-button-theme">',
        "</style>",
    )
    assert "border-radius:8px!important" in css
    assert "padding:9px 13px!important" in css
    assert "background:#222631!important" in css
    assert "color:var(--text)!important" in css
    assert ".market-hub-tab.active" in css
    assert "background:#2478d4!important" in css
    assert "body.light-theme .market-hub-tab" in css
    assert "body.light-theme .market-hub-tab.active" in css


def test_market_hub_tab_theme_does_not_change_navigation_behavior():
    tabs = block_after(HTML, '<div class="market-hub-tabs"', '</div>')
    for name in ("rankings", "commodities", "moedas", "indices"):
        assert f"onclick=\\"selectMarketHubTab('{name}')\\"" in tabs
