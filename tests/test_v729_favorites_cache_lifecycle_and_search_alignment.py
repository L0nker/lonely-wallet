from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(source: str, start: str, end: str) -> str:
    left = source.index(start)
    right = source.index(end, left + len(start))
    return source[left:right]


def test_explicit_favorite_removal_deletes_only_that_asset_and_its_persistent_cache():
    route = block_after(
        MAIN,
        "@app.route('/api/favoritos', methods=['GET', 'POST', 'DELETE'])",
        "def _favorite_market_cache_get(",
    )
    assert "SAVEPOINT remove_favorite_with_cache" in route
    assert "DELETE FROM watchlist_assets WHERE ticker=? AND tipo=?" in route
    assert "DELETE FROM favorite_market_cache WHERE ticker=? AND tipo=?" in route
    assert route.index("DELETE FROM watchlist_assets") < route.index("DELETE FROM favorite_market_cache")
    assert "connection.commit()" in route
    assert "FAVORITES_QUOTE_CACHE.pop(_favorite_memory_cache_key(tipo, ticker), None)" in route
    assert "connection.rollback()" in route


def test_favorite_market_snapshots_are_not_deleted_by_age():
    getter = block_after(MAIN, "def _favorite_market_cache_get(", "def _favorite_market_cache_store(")
    writer = block_after(MAIN, "def _favorite_market_cache_store(", "def _favorite_number(")
    quote = block_after(MAIN, "def _favorite_asset_quote_snapshot(", "@app.route('/api/favoritos/cotacoes')")
    assert "Não há expiração destrutiva por idade" in getter
    assert "SELECT payload_json,updated_at FROM favorite_market_cache" in getter
    assert "DELETE FROM favorite_market_cache" not in getter
    assert "ON CONFLICT(tipo,ticker) DO UPDATE" in writer
    assert "SELECT 1 FROM watchlist_assets WHERE ticker=? AND tipo=?" in writer
    assert "_favorite_market_cache_store(tipo, ticker, result)" in quote
    # TTLs decide when to re-query a source, not when to purge the saved row.
    assert "_favorite_snapshot_cache_ttl(tipo, persisted)" in quote
    assert "DELETE FROM favorite_market_cache" not in quote


def test_other_api_cache_cleanup_does_not_purge_favorites_snapshots():
    cleanup = block_after(MAIN, "def _api_cache_cleanup(", "def _api_usage_snapshot(")
    assert "DELETE FROM api_response_cache" in cleanup
    assert "DELETE FROM favorite_market_cache" not in cleanup


def test_favorite_search_suggestion_price_and_add_button_are_right_aligned():
    styles = block_after(HTML, '<style id="v7-0-29-favorite-search-actions-right-alignment">', "</style>")
    assert "#favoriteSearchResults .favorite-result-card" in styles
    assert "grid-template-columns:minmax(0,1fr) max-content!important" in styles
    assert "#favoriteSearchResults .favorite-result-actions" in styles
    assert "justify-self:end!important" in styles
    assert "width:max-content!important" in styles
    assert "justify-content:flex-end!important" in styles
    assert "min-width:105px!important" in styles
    assert "min-width:104px!important" in styles
    mobile = styles[styles.index("@media(max-width:620px)"):]
    assert "grid-template-columns:minmax(0,1fr)!important" in mobile
    assert "grid-row:2!important" in mobile
    assert "justify-self:end!important" in mobile
    assert "width:max-content!important" in mobile

    render = block_after(HTML, "function renderFavoriteSearchResults(){", "function scheduleFavoriteAssetSearch(")
    assert '<div class="favorite-result-actions">${favoritePriceMarkup(item,null,true)}<button' in render


def test_release_metadata_is_7_0_29():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert version == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
