import unittest

from app.market_overview import parse_investidor10_asset_classifications


class Investidor10ClassificationParserTests(unittest.TestCase):
    def test_stock_sector_and_segment_are_extracted_from_company_information_section(self):
        page = """
        <main>
          <h2>INFORMAÇÕES SOBRE A EMPRESA</h2>
          <div>Liquidez Média Diária ?</div>
          <div>R$ 2,05 Bilhões</div>
          <div>R$ 2.050.172.000</div>
          <div>? Setor Petróleo, Gás e Biocombustíveis</div>
          <div>? Segmento Exploração, Refino e Distribuição</div>
          <h2>Regiões onde Petrobras gera receita</h2>
        </main>
        """
        parsed = parse_investidor10_asset_classifications(page, "acao")
        self.assertEqual(parsed["setor"], "Petróleo, Gás e Biocombustíveis")
        self.assertEqual(parsed["segmento"], "Exploração, Refino e Distribuição")

    def test_fii_segment_and_fund_type_are_extracted_from_detail_fields(self):
        page = """
        <main>
          <h2>INFORMAÇÕES SOBRE HGLG11</h2>
          <div>SEGMENTO</div><div>Logístico / Indústria / Galpões</div>
          <div>TIPO DE FUNDO</div><div>Fundo de Tijolo</div>
          <div>PRAZO DE DURAÇÃO</div><div>Indeterminado</div>
        </main>
        """
        parsed = parse_investidor10_asset_classifications(page, "fii")
        self.assertEqual(parsed["segmento"], "Logístico / Indústria / Galpões")
        self.assertEqual(parsed["tipo_fii"], "Fundo de Tijolo")

    def test_unknown_kind_or_missing_classification_returns_empty_data(self):
        self.assertEqual(parse_investidor10_asset_classifications("<div>Sem dados</div>", "acao"), {})
        self.assertEqual(parse_investidor10_asset_classifications("<div>Setor X</div>", "crypto"), {})


if __name__ == "__main__":
    unittest.main()
