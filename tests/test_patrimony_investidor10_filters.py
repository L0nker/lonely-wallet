"""Public Investidor10 classification data used by the Patrimônio donut filters."""
import unittest
from pathlib import Path

from app.market_overview import parse_investidor10_patrimony_classification

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


class Investidor10PatrimonyClassificationTests(unittest.TestCase):
    def test_stock_page_provides_sector_and_segment(self):
        html = """
        <section>
          <h2>INFORMAÇÕES SOBRE A EMPRESA</h2>
          <div>Segmento de Listagem Nível 2</div>
          <div>Free Float 60,70%</div>
          <div>Setor Petróleo, Gás e Biocombustíveis</div>
          <div>Segmento Exploração, Refino e Distribuição</div>
          <h2>Regiões onde a empresa gera receita</h2>
        </section>
        """
        result = parse_investidor10_patrimony_classification(html, "acao", "PETR4")
        self.assertEqual(result["setor"], "petroleo, gas e biocombustiveis")
        self.assertEqual(result["segmento"], "exploracao, refino e distribuicao")
        self.assertEqual(result["fonte"], "Investidor10")

    def test_fii_page_provides_fund_type_and_segment(self):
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
        self.assertEqual(result["segmento"], "logistico / industria / galpoes")
        self.assertEqual(result["tipo_fundo"], "fundo de tijolo")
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

    def test_endpoint_fetches_only_current_stocks_and_fiis_through_sqlite_cache(self):
        start = MAIN.index("@app.route('/api/patrimonio/classificacoes')")
        end = MAIN.index("def position_quantity_on_date_details", start)
        route = MAIN[start:end]
        self.assertIn("carteira(use_cached_quotes=True)", route)
        self.assertIn("kind not in ('acao', 'fii')", route)
        self.assertIn("_provider_get(", route)
        self.assertIn("cache_ttl=12 * 3600", route)
        self.assertIn("stale_ttl=30 * 86400", route)
        self.assertIn("parse_investidor10_patrimony_classification(", route)

    def test_donut_filters_match_the_public_investidor10_reference(self):
        self.assertIn("Tipo de ativos", HTML)
        self.assertIn("Exposição ao exterior", HTML)
        self.assertIn("Por setor", HTML)
        self.assertIn("Por tipo", HTML)
        self.assertIn("Por segmento", HTML)
        self.assertIn("patrimonyClassificationSignature", HTML)
        self.assertIn("setPatrimonyOverviewMode(", HTML)
        self.assertIn("setPatrimonyCategoryMode(", HTML)
        self.assertIn("Não classificado", HTML)


if __name__ == "__main__":
    unittest.main()
