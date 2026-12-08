"""Public Investidor10 classification data and persistent cache for Patrimônio donuts."""
import unittest
from pathlib import Path

from app.market_overview import parse_investidor10_patrimony_classification


ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
MARKET = (ROOT / "app" / "market_overview.py").read_text(encoding="utf-8")


class Investidor10PatrimonyClassificationTests(unittest.TestCase):
    def test_stock_page_provides_capitalized_sector_and_segment(self):
        html = """
        <section>
          <h2>INFORMAÇÕES SOBRE A EMPRESA</h2>
          <div>Segmento de Listagem Nível 2</div>
          <div>Free Float 60,70%</div>
          <div>Setor Petróleo, Gás e Biocombustíveis</div>
          <div>Segmento Exploração, Refino e Distribuição</div>
          <h2>Regiões onde Petrobras gera receita</h2>
        </section>
        """
        result = parse_investidor10_patrimony_classification(html, "acao", "PETR4")
        self.assertEqual(result["setor"], "Petroleo, gas e biocombustiveis")
        self.assertEqual(result["segmento"], "Exploracao, refino e distribuicao")
        self.assertEqual(result["fonte"], "Investidor10")

    def test_bb_seguros_text_is_reduced_to_sector_name(self):
        html = """
        <section>
          <h2>INFORMAÇÕES SOBRE A EMPRESA</h2>
          <div>Setor Seguradoras clientes segurados da BB Seguros participantes de previdência da Brasilprev 10 a max 10 a max 10 anos max</div>
          <div>Segmento Seguros Diversos</div>
        </section>
        """
        result = parse_investidor10_patrimony_classification(html, "acao", "BBSE3")
        self.assertEqual(result["setor"], "Seguradoras")
        self.assertEqual(result["segmento"], "Seguros diversos")

    def test_fii_page_provides_capitalized_fund_type_and_segment(self):
        html = """
        <section>
          <h2>INFORMAÇÕES SOBRE HGLG11</h2>
          <div>Razão Social CSHG Logística</div>
          <div>SEGMENTO Logístico / Indústria / Galpões</div>
          <div>TIPO DE FUNDO Fundo de Tijolo</div>
          <div>PRAZO DE DURAÇÃO Indeterminado</div>
        </section>
        """
        result = parse_investidor10_patrimony_classification(html, "fii", "HGLG11")
        self.assertEqual(result["segmento"], "Logistico / industria / galpoes")
        self.assertEqual(result["tipo_fundo"], "Fundo de tijolo")
        self.assertEqual(result["fonte"], "Investidor10")

    def test_parser_does_not_guess_when_classification_is_missing(self):
        self.assertEqual(
            parse_investidor10_patrimony_classification("<p>Ativo sem setor publicado</p>", "acao", "TEST3"),
            {},
        )
        self.assertEqual(
            parse_investidor10_patrimony_classification("<p>Ativo sem tipo publicado</p>", "fii", "TEST11"),
            {},
        )

    def test_endpoint_uses_wallet_sqlite_cache_before_any_source_request(self):
        start = MAIN.index("@app.route('/api/patrimonio/classificacoes')")
        end = MAIN.index("def position_quantity_on_date_details", start)
        route = MAIN[start:end]
        self.assertIn("_api_cache_connection()", route)
        self.assertIn("_patrimony_classification_cache_read(connection, ticker, kind)", route)
        self.assertIn("fetch_targets = list(missing_assets)", route)
        self.assertIn("if missing_assets:", route)
        self.assertIn("_provider_get(", route)
        self.assertIn("cache_persistente=True", route)
        self.assertIn("ativos_consultados=consulted", route)
        self.assertIn("PRIMARY KEY(tipo,ticker)", MAIN)

    def test_cache_persists_successful_and_negative_lookups_per_wallet_database(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS patrimony_classification_cache", MAIN)
        self.assertIn("payload_json TEXT NOT NULL DEFAULT '{}'", MAIN)
        self.assertIn("status TEXT NOT NULL DEFAULT 'unclassified'", MAIN)
        self.assertIn("def _patrimony_classification_cache_read(", MAIN)
        self.assertIn("def _patrimony_classification_cache_write(", MAIN)
        self.assertIn("connection.commit()", MAIN[MAIN.index("def _patrimony_classification_cache_write("):MAIN.index("@app.route('/api/patrimonio/classificacoes')")])

    def test_old_transport_failures_are_retried_only_when_a_new_asset_is_added(self):
        route = MAIN[MAIN.index("@app.route('/api/patrimonio/classificacoes')"):MAIN.index("def position_quantity_on_date_details")]
        self.assertIn("temporarily_unavailable", route)
        self.assertIn("if missing_assets:", route)
        self.assertIn("transport failures once", route)
        self.assertNotIn("expires_at", route)

    def test_donut_filters_match_the_public_investidor10_reference_and_capitalize_cached_labels(self):
        self.assertIn("Tipo de ativos", HTML)
        self.assertIn("Exposição ao exterior", HTML)
        self.assertIn("Por setor", HTML)
        self.assertIn("Por tipo", HTML)
        self.assertIn("Por segmento", HTML)
        self.assertIn("function patrimonyCapitalizedLabel(value)", HTML)
        self.assertIn("patrimonyCapitalizedLabel(labelFor(item))", HTML)
        self.assertIn("Seguradoras", MARKET)

    def test_patrimony_overview_legend_has_hidden_scrollbar_for_long_asset_lists(self):
        style_start = HTML.index('<style id="patrimony-investidor10-filters">')
        style_end = HTML.index("</style>", style_start)
        styles = HTML[style_start:style_end]
        self.assertIn("#allocationList,", styles)
        self.assertIn("#patrimonyCategoryBreakdown .patrimony-category-card .patrimony-asset-list{", styles)
        self.assertIn("max-height:585px!important", styles)
        self.assertIn("overflow-y:auto!important", styles)
        self.assertIn("scrollbar-width:none!important", styles)
        self.assertIn("#allocationList::-webkit-scrollbar,", styles)
        self.assertIn("#patrimonyCategoryBreakdown .patrimony-category-card .patrimony-asset-list::-webkit-scrollbar{", styles)
        self.assertIn("display:none!important", styles)
        self.assertIn("const PATRIMONY_LEGEND_VISIBLE_ROWS=15;", HTML)
        self.assertIn("rows.slice(0,PATRIMONY_LEGEND_VISIBLE_ROWS)", HTML)
        self.assertIn("applyPatrimonyLegendScrollLimit(list)", HTML)
        self.assertIn("applyPatrimonyLegendScrollLimits()", HTML)
        self.assertIn("const PATRIMONY_LEGEND_VISIBLE_ROWS=15;", HTML)
        self.assertIn("rows.slice(0,PATRIMONY_LEGEND_VISIBLE_ROWS)", HTML)
        self.assertIn("applyPatrimonyLegendScrollLimit(list)", HTML)
        self.assertIn("applyPatrimonyLegendScrollLimits()", HTML)
        self.assertIn("window.addEventListener('resize',applyPatrimonyLegendScrollLimits", HTML)


if __name__ == "__main__":
    unittest.main()
