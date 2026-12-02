import json
import unittest
from pathlib import Path

from app.market_overview import parse_investidor10_asset_rankings

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / 'app' / 'main.py').read_text(encoding='utf-8')
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


def ranking_card(title, route, ticker, name, value, pos=1, logo=''):
    logo_html = f'<img src="https://investidor10.com.br/assets/{logo}" alt="{name}">' if logo else ''
    return f'''<div class="flex flex-col border rounded min-w-[323px] max-w-[390px]">
      <h3>{title}</h3>
      <a class="cursor-pointer group" href="https://investidor10.com.br/{route}/{ticker.lower()}/">
       <span class="text-label-lg ranking-item-{pos}">#{pos}</span>
       {logo_html}
       <span class="text-label-lg">{ticker}</span>
       <span class="text-label-default">{name}</span>
       <div class="text-right grow text-nowrap"><span class="text-label-lg">{value}</span></div>
      </a>
      <a href="https://investidor10.com.br/{route}/rankings/example/"><span>Ver Rankings</span></a>
    </div>'''


class AssetRankingsParserTests(unittest.TestCase):
    def test_reads_three_rank_cards_from_investidor10_homepage_structure(self):
        html = ''.join([
            ranking_card('Maiores Valor de Mercado', 'acoes', 'PETR4', 'Petrobras', 'R$ 578,73 B', logo='petr4.jpg'),
            ranking_card('Maiores Dividend Yield', 'acoes', 'GRND3', 'Grendene', '35,86%'),
            ranking_card('Maiores Receitas', 'acoes', 'VALE3', 'Vale', 'R$ 200 B'),
            ranking_card('FIIs de Maiores Dividend Yield', 'fiis', 'HGLG11', 'CSHG Logística', '9,20%', logo='building.svg'),
            ranking_card('Maior Capitalização', 'criptomoedas', 'BTC', 'Bitcoin', 'US$ 1,22 T'),
        ])
        actions = parse_investidor10_asset_rankings(html, 'acao')
        fiis = parse_investidor10_asset_rankings(html, 'fii')
        crypto = parse_investidor10_asset_rankings(html, 'cripto')
        self.assertEqual([item['titulo'] for item in actions], [
            'Maiores Valor de Mercado', 'Maiores Dividend Yield', 'Maiores Receitas'])
        self.assertEqual(actions[0]['itens'][0]['ticker'], 'PETR4')
        self.assertEqual(actions[0]['itens'][0]['valor'], 'R$ 578,73 B')
        self.assertEqual(actions[0]['href'], 'https://investidor10.com.br/acoes/rankings/example/')
        self.assertEqual(fiis[0]['itens'][0]['ticker'], 'HGLG11')
        self.assertEqual(crypto[0]['itens'][0]['ticker'], 'BTC')

    def test_unknown_category_and_external_targets_are_not_returned(self):
        html = '''<div class="min-w-[323px]"><h3>Maiores Valor de Mercado</h3>
        <a href="https://evil.example/acoes/petr4/"><span class="text-label-lg">PETR4</span></a>
        <a href="https://investidor10.com.br/acoes/rankings/mercado/"><span>Ver Rankings</span></a></div>'''
        self.assertEqual(parse_investidor10_asset_rankings(html, 'acao'), [])
        self.assertEqual(parse_investidor10_asset_rankings(html, 'anything'), [])


class CalculatorScopeAndRankingsUiTests(unittest.TestCase):
    def test_backend_enforces_bazin_and_graham_asset_classes(self):
        self.assertIn("if method == 'graham' and tipo != 'acao'", MAIN)
        self.assertIn("if method == 'bazin' and tipo not in ('acao', 'fii')", MAIN)
        self.assertIn("O DY mínimo exigido deve ser maior que zero e não pode exceder 100%", MAIN)
        self.assertIn("calculate_bazin(events, minimum_yield", MAIN)

    def test_automatic_bazin_has_editable_six_percent_default_and_same_manual_value(self):
        self.assertIn('id="bazinAutoYield"', HTML)
        self.assertIn('value="6" oninput="syncBazinAutoYield', HTML)
        self.assertIn("syncBazinAutoYield('manual')", HTML)
        self.assertIn("syncBazinAutoYield('auto')", HTML)
        self.assertIn("params.set('dy_minimo'", HTML)

    def test_rankings_page_is_next_to_distribution_and_uses_investidor10_api(self):
        nav = HTML[HTML.index('<nav class="nav" id="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav" id="nav"'))]
        self.assertLess(nav.index('data-page="distribuicao"'), nav.index('data-page="rankings"'))
        self.assertLess(nav.index('data-page="rankings"'), nav.index('data-page="indices"'))
        self.assertIn('id="page-rankings"', HTML)
        self.assertIn("/api/rankings/ativos?tipo=", HTML)
        self.assertIn("_provider_get('investidor10', url", MAIN)
        self.assertIn('parse_investidor10_asset_rankings', MAIN)

    def test_rankings_exposes_four_investidor10_categories(self):
        for value in ('acao', 'fii', 'stocks', 'cripto'):
            self.assertIn(f'data-ranking-type="{value}"', HTML)
        self.assertIn('asset-rankings-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))', HTML)

    def test_graham_is_locked_to_stocks_and_bazin_is_limited_to_actions_and_fiis(self):
        page = HTML[HTML.index('<section id="page-calculadora"'):HTML.index('<section id="page-favoritos"')]
        self.assertIn('<select id="grahamAutoType" disabled', page)
        self.assertIn('<option value="acao" selected>Ações</option>', page)
        bazin = page[page.index('id="bazinAutoType"'):page.index('id="bazinAutoSearchField"')]
        self.assertIn('value="acao"', bazin)
        self.assertIn('value="fii"', bazin)
        self.assertNotIn('value="etf"', bazin)

    def test_selected_asset_cards_have_fixed_height_and_five_equal_cells(self):
        self.assertIn('.valuation-auto-result{grid-template-columns:repeat(5,minmax(0,1fr))}', HTML)
        self.assertIn('.valuation-auto-summary{box-sizing:border-box;min-width:0;min-height:76px;height:76px', HTML)
        self.assertIn('favoriteAbbreviatedAssetName(state.selected.nome)', HTML)

    def test_version_metadata_is_7_0_12(self):
        self.assertEqual((ROOT / 'VERSION').read_text(encoding='utf-8').strip(), '7.0.12')
        compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn('version: "7.0.12"', compose)
        status = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
        self.assertEqual(status['application_version'], '7.0.12')


if __name__ == '__main__':
    unittest.main()
