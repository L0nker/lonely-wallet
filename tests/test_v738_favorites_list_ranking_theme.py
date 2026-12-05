from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_favorites_my_list_uses_rankings_card_surface_and_header():
    css = block_after(
        HTML,
        '<style id="v7-0-37-favorites-list-ranking-card-theme">',
        "</style>",
    )
    assert "padding:0!important" in css
    assert "background:var(--panel)!important" in css
    assert "border-radius:12px!important" in css
    assert "min-height:72px!important" in css
    assert "background:var(--panel2)!important" in css
    assert "text-align:center!important" in css
    assert "grid-template-columns:minmax(0,1fr)!important" in css


def test_favorites_my_list_rows_use_ranking_separators_without_individual_cards():
    css = block_after(
        HTML,
        '<style id="v7-0-37-favorites-list-ranking-card-theme">',
        "</style>",
    )
    assert ".favorites-list-panel .favorites-asset-list>.favorite-asset-card:not(.favorite-result-card)" in css
    assert "border-bottom:1px solid var(--line)!important" in css
    assert "border-radius:0!important" in css
    assert ":hover" in css
    assert "body.light-theme .favorites-list-panel" in css


def test_favorites_my_list_keeps_existing_asset_data_and_actions():
    renderer = block_after(HTML, "function renderFavoriteGroups(){", "function applyFavoriteQuoteBatch(")
    assert "FAVORITE_ASSET_ORDER" in renderer
    assert "favorites-class-group" in renderer
    assert "favoriteMetricsMarkup(item,quote)" in renderer
    assert "favoritePriceMarkup(item,quote,false)" in renderer
    assert "removeFavoriteAsset(" in renderer
    assert "openFavoriteAssetInCalculator(" in renderer


def test_favorites_my_list_keeps_mobile_layout_rules():
    css = block_after(
        HTML,
        '<style id="v7-0-37-favorites-list-ranking-card-theme">',
        "</style>",
    )
    assert "@media(max-width:760px)" in css
    assert ".favorites-list-panel .favorites-class-heading{padding:10px 12px!important}" in css
