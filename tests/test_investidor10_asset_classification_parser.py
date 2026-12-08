import unittest

from app.market_overview import parse_investidor10_asset_classifications


class Investidor10AssetClassificationParserTests(unittest.TestCase):
    def test_stock_page_returns_sector_and_segment_with_accents(self):
        html = """
        <main>
          <h2>INFORMAÇÕES SOBRE A EMPRESA</h2>
          <div>Liquidez Média Diária ?</div>
          <div>R$ 2,05 Bilhões</div>
          <div>R$ 2.045.538.000</div>
          <div>? Setor Petróleo, Gás e Biocombustíveis</div>
          <div>? Segmento Exploração, Refino e Distribuição</div>
          <h2>Regiões onde Petrobras gera receita</h2>
        </main>
        """
        result = parse_investidor10_asset_classifications(html, 'acao')
        self.assertEqual(result.get('setor'), 'Petróleo, Gás e Biocombustíveis')
        self.assertEqual(result.get('segmento'), 'Exploração, Refino e Distribuição')

    def test_fii_page_returns_segment_and_fund_type(self):
        html = """
        <main>
          <h2>INFORMAÇÕES SOBRE HGLG11</h2>
          <div>SEGMENTO</div><div>Logístico / Indústria / Galpões</div>
          <div>TIPO DE FUNDO</div><div>Fundo de Tijolo</div>
          <div>PRAZO DE DURAÇÃO</div><div>Indeterminado</div>
        </main>
        """
        result = parse_investidor10_asset_classifications(html, 'fii')
        self.assertEqual(result.get('segmento'), 'Logístico / Indústria / Galpões')
        self.assertEqual(result.get('tipo_fii'), 'Fundo de Tijolo')

    def test_unknown_type_and_unavailable_fields_return_empty(self):
        self.assertEqual(parse_investidor10_asset_classifications('<div>Dados</div>', 'cripto'), {})
        self.assertEqual(parse_investidor10_asset_classifications('<div>Dados</div>', 'acao'), {})


if __name__ == '__main__':
    unittest.main()
