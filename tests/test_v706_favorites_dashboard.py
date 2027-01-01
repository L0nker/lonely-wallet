from pathlib import Path
import ast
import json

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_favorites_page_is_available_from_its_header_shortcut():
    nav = block_after(HTML, '<nav class="nav" id="nav"', '</nav>')
    assert 'data-page="favoritos"' not in nav
    assert 'id="favoritesShortcut"' in HTML
    assert 'id="page-favoritos"' in HTML
    assert "favoritos:'Favoritos'" in HTML
    assert "if(name==='favoritos')loadFavoritesPage();" in HTML


def test_favorites_page_supports_search_by_equity_class_and_groups_saved_assets():
    page = block_after(HTML, '<section id="page-favoritos"', '<section id="page-seguranca"')
    for element_id in ('favoriteAssetType', 'favoriteSearchQuery', 'favoriteSearchResults', 'favoriteAssetGroups'):
        assert f'id="{element_id}"' in page
    for label in ('Ações', 'FIIs', 'ETFs', 'ETFs Internacionais', 'BDRs', 'Stocks', 'REITs', 'Criptomoedas'):
        assert label in page
    assert 'Organizada por classe de ativo' in page


def test_favorites_cards_show_logo_name_ticker_and_current_quote():
    js = block_after(HTML, 'function renderFavoriteGroups(){', 'async function loadFavoritesPage(')
    assert "assetLogoMarkup(item.ticker,key,'standard',item.logo||'')" in js
    assert 'favoriteInvestidor10NameMarkup(item,key)' in js
    assert 'item.ticker' in js
    assert 'favoritePriceMarkup(item,quote,false)' in js
    quote_helper = block_after(HTML, 'function favoritePriceMarkup(', 'function renderFavoriteSearchResults(')
    assert 'Aguardando dado' in quote_helper
    assert 'Última cotação conhecida' in quote_helper
    assert 'atualizado_em' in quote_helper


def test_favorites_search_uses_existing_variable_asset_search_endpoint():
    js = block_after(HTML, 'async function searchFavoriteAssets(){', 'async function addFavoriteAsset(')
    assert "'/api/ativos/busca?q='" in js
    assert "favoriteAssetType" in js
    assert "query.length<2" in js


def test_favorites_are_added_and_removed_without_triggering_portfolio_refresh():
    add = block_after(HTML, 'async function addFavoriteAsset(', 'async function removeFavoriteAsset(')
    remove = HTML[HTML.index('async function removeFavoriteAsset('):HTML.index('\nfunction updateDocumentIdentity(')]
    assert "api('/api/favoritos'" in add
    assert "method:'POST'" in add and 'skipAutoRefresh:true' in add
    assert "api('/api/favoritos'" in remove
    assert "method:'DELETE'" in remove and 'skipAutoRefresh:true' in remove


def test_favorites_storage_is_wallet_database_scoped_and_does_not_write_positions():
    schema = block_after(MAIN, 'CREATE TABLE IF NOT EXISTS watchlist_assets', 'CREATE TABLE IF NOT EXISTS distribuicao_alvo')
    assert 'UNIQUE(ticker, tipo)' in schema
    assert 'created_at TEXT NOT NULL' in schema
    route_start = MAIN.index("@app.route('/api/favoritos', methods=['GET', 'POST', 'DELETE'])")
    route_end = MAIN.index('\ndef _favorite_market_cache_get', route_start)
    route = MAIN[route_start:route_end]
    assert 'FROM watchlist_assets' in route
    assert 'INSERT OR IGNORE INTO watchlist_assets' in route
    assert 'DELETE FROM watchlist_assets' in route
    assert 'operacoes' not in route and 'proventos' not in route and 'distribuicao_alvo' not in route
    assert 'database_path = active_db_path()' in MAIN


def test_favorites_quote_endpoint_returns_price_currency_source_date_and_stale_state():
    assert "@app.route('/api/favoritos/cotacoes')" in MAIN
    quote = block_after(MAIN, 'def _favorite_asset_quote_snapshot(', "@app.route('/api/favoritos/cotacoes')")
    for key in ('cotacao_disponivel', 'cotacao', 'moeda', 'fonte', 'atualizado_em', 'desatualizada'):
        assert f"'{key}'" in quote
    assert "tipo in ('stocks', 'reit')" in quote
    assert "tipo == 'cripto'" in quote
    assert "quote = cotacao(ticker" in quote
    assert '_favorite_snapshot_cache_ttl(tipo, persisted)' in quote


def test_quote_refresh_endpoint_is_read_only_and_uses_active_wallet_context():
    route = block_after(MAIN, "@app.route('/api/favoritos/cotacoes')", "@app.route('/api/consulta-ativos/ranking')")
    assert 'SELECT ticker,tipo,nome,logo,provider,created_at,updated_at' in route
    assert 'for row in rows' in route
    assert '_favorite_asset_quote_worker(row, force_refresh=force_refresh)' in route
    assert 'with app.app_context()' in MAIN
    assert 'INSERT INTO' not in route and 'UPDATE ' not in route and 'DELETE FROM' not in route
    assert 'requested_at' in route


def test_release_metadata_is_v707_and_readme_remains_version_neutral():
    compose_version = f'version: "{VERSION}"'
    chart = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
    assert VERSION == CURRENT_VERSION
    assert compose_version in COMPOSE
    assert COMPOSE.count(f'v={VERSION}') == 2
    assert chart['application_version'] == VERSION
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert '## Changelog' not in readme
    assert 'Destaques da versão' not in readme


def test_python_source_parses_after_favorites_page_and_quote_route_additions():
    ast.parse(MAIN)


def test_favorite_asset_names_link_to_the_corresponding_investidor10_page():
    helper = block_after(HTML, 'function favoriteInvestidor10NameMarkup(', 'function favoritePriceMarkup(')
    assert 'investidor10AssetUrl(ticker,kind||item?.tipo||\'\')' in helper
    assert 'target="_blank"' in helper
    assert 'rel="noopener noreferrer"' in helper
    assert 'aria-label="Abrir ' in helper
    assert 'escapeHTML(name)' in helper
    assert 'escapeHTML(ticker)' in helper


def test_favorite_search_results_and_saved_cards_use_the_investidor10_name_link():
    search = block_after(HTML, 'function renderFavoriteSearchResults(){', 'function renderFavoriteGroups(){')
    saved = block_after(HTML, 'function renderFavoriteGroups(){', 'async function loadFavoritesPage(')
    assert 'favoriteInvestidor10NameMarkup(item,item.tipo)' in search
    assert 'favoriteInvestidor10NameMarkup(item,key)' in saved
    assert 'addFavoriteAsset(' in search
    assert 'removeFavoriteAsset(' in saved


def test_favorites_search_is_live_autocomplete_and_not_a_manual_only_search():
    page = block_after(HTML, '<section id="page-favoritos"', '<section id="page-seguranca"')
    assert 'oninput="scheduleFavoriteAssetSearch()"' in page
    assert 'onchange="scheduleFavoriteAssetSearch(0)"' in page
    assert 'id="favoriteSearchResults"' in page
    assert 'role="list"' in page
    js = block_after(HTML, 'function scheduleFavoriteAssetSearch(', 'function renderFavoriteGroups(){')
    assert 'setTimeout(()=>{favoritePageState.searchTimer=null;searchFavoriteAssets();}' in js
    assert 'favoritePageState.searchController.abort()' in js
    assert 'closeFavoriteSearchSuggestions()' in js


def test_favorite_autocomplete_rows_have_consistent_full_width_layout():
    styles = block_after(HTML, '<style id="v7-0-7-favorites-autocomplete">', '</style>')
    assert '.favorites-search-results{position:absolute' in styles
    assert 'grid-template-columns:minmax(0,1fr)' in styles
    assert 'width:100%' in styles
    assert '.favorite-result-card{' in styles and 'width:100%' in styles
    assert 'box-sizing:border-box' in styles
    render = block_after(HTML, 'function renderFavoriteSearchResults(){', 'function scheduleFavoriteAssetSearch(')
    assert 'favorite-result-card' in render
    assert 'favorite-result-actions' in render
    assert 'favoritePriceMarkup(item,null,true)' in render
