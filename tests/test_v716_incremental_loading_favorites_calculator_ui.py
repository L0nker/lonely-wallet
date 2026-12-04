import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


class V716IncrementalLoadingAndLayoutTests(unittest.TestCase):
    def test_bazin_label_and_help_copy_are_clean(self):
        self.assertIn('<label for="bazinAutoYield">DY mínimo exigido (%)</label>', HTML)
        self.assertIn('value="6" oninput="syncBazinAutoYield()"', HTML)
        self.assertNotIn("bazinAutoYieldHelp", HTML)
        self.assertNotIn("Padrão: 6%. O preço-teto é recalculado ao alterar o DY.", HTML)
        favorites = HTML[HTML.index('<div id="favoritesCalculatorSection"'):HTML.index('<section id="page-seguranca"')]
        self.assertIn('Calculadoras automáticas', favorites)
        self.assertNotIn('bazinDividends', favorites)
        self.assertNotIn('bazinYield', favorites)
        self.assertNotIn('grahamLpa', favorites)
        self.assertNotIn('grahamVpa', favorites)

    def test_bazin_automatic_fields_share_aligned_three_column_row(self):
        self.assertIn(".valuation-auto-controls-bazin{grid-template-columns:minmax(138px,.72fr) minmax(220px,1.55fr) minmax(138px,.72fr)!important", HTML)
        self.assertIn(".valuation-auto-controls-bazin .field{display:grid!important;grid-template-rows:minmax(1.4em,auto) 42px!important", HTML)

    def test_currency_icon_uses_commodity_icon_style(self):
        self.assertIn("market-overview-icon-tile--commodity market-overview-currency-tile", HTML)
        self.assertIn("background:transparent!important;border:0!important;border-radius:0!important;box-shadow:none!important", HTML)

    def test_hidden_ranking_fallback_does_not_override_hidden_attribute(self):
        self.assertIn(".asset-ranking-logo .asset-ranking-logo-fallback[hidden],", HTML)
        self.assertIn(".asset-ranking-logo img.asset-logo[hidden]{display:none!important}", HTML)
        self.assertIn(".asset-ranking-logo img.asset-logo[hidden]{display:none!important}", HTML)

    def test_quote_is_rendered_after_metrics_in_favorites(self):
        self.assertIn("${favoriteMetricsMarkup(item,quote)}${favoritePriceMarkup(item,quote,false)}", HTML)
        self.assertIn(".favorites-asset-list>.favorite-asset-card:not(.favorite-result-card) .favorite-asset-quote{grid-column:3;grid-row:1", HTML)

    def test_pluggy_manager_close_x_removed(self):
        self.assertIn("<h3 id=\"pluggyManagerTitle\">Gerenciar API Pluggy</h3>", HTML)
        self.assertNotIn("aria-label=\"Fechar\">✕</button></div><div class=\"pluggy-manager-content\">", HTML)
        self.assertIn("onclick=\"togglePluggyManager()\"", HTML)

    def test_boot_overlay_is_not_active_until_runtime_identifies_a_new_process(self):
        self.assertIn("class=\"dashboard-data-wait\"", HTML)
        self.assertNotIn("class=\"dashboard-data-wait active\"", HTML)
        self.assertIn("dashboardBootReady||!dashboardBootLoaderVisible", HTML)
        self.assertIn("/api/runtime", HTML)
        self.assertIn("localStorage.setItem(DASHBOARD_BOOT_STORAGE_KEY,dashboardRuntimeBootId)", HTML)
        self.assertIn("schedulePluggySyncAfterDashboardIdle();", HTML)
        self.assertIn("dashboardFullRefreshInFlight||Boolean(dashboardFullRetryTimer)", HTML)
        self.assertNotIn("refresh();loadDistribution();autoSyncPluggyOnPageLoad();", HTML)

    def test_runtime_endpoint_returns_process_boot_identifier(self):
        self.assertIn("@app.route('/api/runtime')", MAIN)
        self.assertIn("return jsonify(boot_id=BOOT_ID, version=APP_VERSION)", MAIN)

    def test_version_metadata_is_716(self):
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), "7.0.31")
        compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("7.0.31", compose)
        self.assertEqual(json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))["application_version"], "7.0.31")


if __name__ == "__main__":
    unittest.main()
