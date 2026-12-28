from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_rankings_explanation_has_space_before_asset_class_tabs():
    css = HTML.split(
        '<style id="v7-0-37-ranking-note-button-spacing">',
        1,
    )[1].split("</style>", 1)[0]
    assert "#marketHubPanel-rankings .asset-rankings-note" in css
    assert "margin-bottom:16px!important" in css


def test_rankings_explanation_remains_before_asset_class_tabs():
    panel = HTML.split(
        '<div id="marketHubPanel-rankings"',
        1,
    )[1].split('<div id="page-commodities"', 1)[0]
    assert panel.index("<h2>Sobre os rankings</h2>") < panel.index(
        'class="asset-rankings-toolbar"'
    )
