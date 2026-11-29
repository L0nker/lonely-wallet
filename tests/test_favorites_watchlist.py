from pathlib import Path
import ast
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
INDEX = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()


class FavoritesWatchlistTests(unittest.TestCase):
    def test_version_and_navigation_position(self):
        self.assertEqual(VERSION, "6.1.32")
        nav = re.search(r'<nav class="nav" id="nav"[\s\S]*?</nav>', INDEX)
        self.assertIsNotNone(nav)
        markup = nav.group(0)
        self.assertLess(markup.index('data-page="favoritos"'), markup.index('data-page="apis"'))
        self.assertIn("♡ Favoritos", markup)
        self.assertIn('version: "6.1.32"', COMPOSE)
        self.assertIn("Versão 6.1.32", README)

    def test_favorites_page_has_investidor10_like_categories_and_controls(self):
        page = re.search(r'<section id="page-favoritos"[\s\S]*?</section>', INDEX)
        self.assertIsNotNone(page)
        html = page.group(0)
        for label in ("Ações", "Fundos Imobiliários", "Stocks", "ETFs Nacionais", "Criptomoedas", "BDRs", "ETFs Internacionais", "REITs"):
            self.assertIn(label, html)
        self.assertIn("Personalizar colunas", html)
        self.assertIn("Adicionar ativo à lista", html)
        self.assertIn("favoritesQuickFilter", html)
        self.assertIn("favoritesTableWrap", html)

    def test_favorites_page_supports_sorting_and_category_specific_columns(self):
        self.assertIn("FAVORITE_TYPE_CONFIG", INDEX)
        for key in ("p_l", "p_vp", "margem_liquida", "dy", "dy12m", "liquidez_diaria", "cotistas", "rank"):
            self.assertIn(key, INDEX)
        self.assertIn("function sortFavorites(key)", INDEX)
        self.assertIn("function saveFavoritesColumnPreferences(type)", INDEX)
        self.assertIn("localStorage.setItem('lonelyWallet.favorites.columns.v1'", INDEX)

    def test_favorites_are_stored_in_the_active_wallet_database(self):
        ast.parse(MAIN)
        self.assertIn("CREATE TABLE IF NOT EXISTS favoritos_ativos", MAIN)
        self.assertIn("UNIQUE(tipo,ticker)", MAIN)
        self.assertIn("@app.route('/api/favoritos', methods=['GET', 'POST'])", MAIN)
        self.assertIn("@app.route('/api/favoritos/<int:favorite_id>', methods=['DELETE'])", MAIN)
        self.assertIn("connection = db()", MAIN)
        self.assertIn("cursor = db().execute('DELETE FROM favoritos_ativos", MAIN)
        self.assertIn("_initialize_wallet_storage(context)", MAIN)

    def test_favorites_search_uses_existing_asset_catalog_and_is_race_safe(self):
        self.assertIn("/api/ativos/busca?tipo=", INDEX)
        self.assertIn("favoritesSearchSequence", INDEX)
        self.assertIn("requestSequence!==favoritesSearchSequence", INDEX)
        self.assertIn("favoritesLoadSequence", INDEX)

    def test_favorite_logos_are_limited_to_known_https_hosts_and_allowed_by_csp(self):
        self.assertIn("icons\\.brapi\\.dev", MAIN)
        self.assertIn("assets\\.coingecko\\.com", MAIN)
        self.assertIn("coin-images\\.coingecko\\.com", MAIN)
        self.assertIn("s\\.yimg\\.com", MAIN)
        csp = re.search(r"Content-Security-Policy.*", MAIN)
        self.assertIsNotNone(csp)
        for host in ("https://icons.brapi.dev", "https://assets.coingecko.com", "https://coin-images.coingecko.com", "https://s.yimg.com"):
            self.assertIn(host, csp.group(0))

    def test_favorites_do_not_replace_or_mutate_portfolio_operations(self):
        self.assertIn("favoritos_ativos", MAIN)
        self.assertNotIn("DELETE FROM operacoes", MAIN[MAIN.index("def favoritos_collection"):MAIN.index("def ranking_consulta_ativos")])
        self.assertNotIn("INSERT INTO operacoes", MAIN[MAIN.index("def favoritos_collection"):MAIN.index("def ranking_consulta_ativos")])
        self.assertIn("não altera lançamentos, posições ou proventos", INDEX)

    def test_investidor10_button_has_neutral_border_in_all_pointer_states(self):
        self.assertIn(".investidor10-link,.investidor10-link:visited,.investidor10-link:hover,.investidor10-link:active{border-color:var(--line)!important", INDEX)


if __name__ == "__main__":
    unittest.main()
