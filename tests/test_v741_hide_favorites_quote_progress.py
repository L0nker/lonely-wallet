from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_favorites_quote_progress_caption_is_hidden():
    css = HTML.split(
        '<style id="v7-0-37-hide-favorites-quote-progress-caption">',
        1,
    )[1].split("</style>", 1)[0]
    assert "#favoriteQuotesProgress{display:none!important}" in css


def test_favorites_progressive_quote_loading_remains_enabled():
    assert 'id="favoriteQuotesProgress"' in HTML
    assert "async function loadFavoriteQuotesProgressively(" in HTML
    assert "applyFavoriteQuoteBatch(batch);" in HTML
    assert "renderFavoriteGroups();" in HTML
