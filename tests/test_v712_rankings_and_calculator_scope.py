import json
import unittest
from pathlib import Path

from app.market_overview import parse_investidor10_asset_rankings

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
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

    def test_first_ranked_item_recovers_ticker_when_page_only_exposes_value_and_link(self):
        html = '''<div class="flex flex-col min-w-[323px]"><h3>Maiores Valor de Mercado</h3>
        <a href="https://investidor10.com.br/acoes/petr4/">
          <span class="text-label-lg ranking-item-1">#1</span>
          <div class="text-right"><span class="text-label-lg">R$ 578,73 B</span></div>
        </a>
        <a href="https://investidor10.com.br/acoes/rankings/mercado/"><span>Ver Rankings</span></a></div>'''
        rows = parse_investidor10_asset_rankings(html, 'acao')[0]['itens']
        self.assertEqual(rows[0]['ticker'], 'PETR4')
        self.assertEqual(rows[0]['nome'], 'PETR4')
        self.assertEqual(rows[0]['valor'], 'R$ 578,73 B')

    def test_rankings_endpoint_can_attach_bundled_company_logos(self):
        self.assertIn('def _attach_bundled_asset_ranking_logos(rankings):', MAIN)
        self.assertIn("'static' / 'asset-ranking-logos'", MAIN)
        self.assertIn("'/static/asset-ranking-logos/", MAIN)
        logo_dir = ROOT / 'app' / 'static' / 'asset-ranking-logos'
        self.assertTrue((logo_dir / 'PETR4.jpg').is_file())
        self.assertTrue((logo_dir / 'AAPL.jpg').is_file())
        self.assertIn("if(/^\\/static\\/asset-ranking-logos\\/", HTML)

    def test_locally_saved_page_image_paths_are_not_used_as_remote_logos(self):
        html = '''<div class="min-w-[323px]"><h3>Maiores Valor de Mercado</h3>
        <a href="https://investidor10.com.br/acoes/petr4/">
          <span class="text-label-lg ranking-item-1">#1</span>
          <img src="./Investidor10 - Ações_files/petr4.jpg" alt="PETR4">
          <span class="text-label-lg">PETR4</span><span class="text-label-default">Petrobras</span>
          <span class="text-label-lg">R$ 578,73 B</span>
        </a><a href="https://investidor10.com.br/acoes/rankings/mercado/"><span>Ver Rankings</span></a></div>'''
        row = parse_investidor10_asset_rankings(html, 'acao')[0]['itens'][0]
        self.assertEqual(row['ticker'], 'PETR4')
        self.assertEqual(row['nome'], 'Petrobras')
        self.assertEqual(row['logo'], '')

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

    def test_automatic_bazin_has_editable_six_percent_default_without_manual_form(self):
        self.assertIn('id="bazinAutoYield"', HTML)
        self.assertIn('value="6" oninput="syncBazinAutoYield()', HTML)
        self.assertIn("calculatorInputNumber('bazinAutoYield')", HTML)
        self.assertIn("params.set('dy_minimo'", HTML)
        self.assertNotIn('id="bazinYield"', HTML)
        self.assertNotIn("syncBazinAutoYield('manual')", HTML)

    def test_rankings_page_is_next_to_distribution_and_uses_investidor10_api(self):
        nav = HTML[HTML.index('<nav class="nav" id="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav" id="nav"'))]
        self.assertLess(nav.index('data-page="distribuicao"'), nav.index('data-page="rankings"'))
        self.assertNotIn('data-page="indices"', nav)
        self.assertNotIn('data-page="moedas"', nav)
        self.assertNotIn('data-page="commodities"', nav)
        tabs = HTML[HTML.index('<div class="market-hub-tabs"'):HTML.index('</div>', HTML.index('<div class="market-hub-tabs"'))]
        expected = ['data-market-hub-tab="rankings"', 'data-market-hub-tab="commodities"', 'data-market-hub-tab="moedas"', 'data-market-hub-tab="indices"']
        self.assertEqual(sorted(expected, key=tabs.index), expected)
        self.assertIn('id="page-rankings"', HTML)
        self.assertIn("/api/rankings/ativos?tipo=", HTML)
        self.assertIn("_provider_get('investidor10', url", MAIN)
        self.assertIn('parse_investidor10_asset_rankings', MAIN)

    def test_rankings_exposes_four_investidor10_categories(self):
        for value in ('acao', 'fii', 'stocks', 'cripto'):
            self.assertIn(f'data-ranking-type="{value}"', HTML)
        self.assertIn('asset-rankings-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))', HTML)

    def test_graham_is_locked_to_stocks_and_bazin_is_limited_to_actions_and_fiis(self):
        page = HTML[HTML.index('<div id="favoritesCalculatorSection"'):HTML.index('<section id="page-seguranca"')]
        self.assertIn('id="bazinAutoPanel"', page)
        self.assertIn('id="grahamAutoPanel"', page)
        self.assertIn('class="valuation-fixed-type"', page)
        self.assertIn('aria-label="Classe fixa: Ações">Ações</div>', page)
        self.assertNotIn('id="grahamAutoType"', page)
        self.assertNotIn('id="bazinDividends"', page)
        self.assertNotIn('id="bazinYield"', page)
        self.assertNotIn('id="grahamLpa"', page)
        self.assertNotIn('id="grahamVpa"', page)
        bazin = page[page.index('id="bazinAutoType"'):page.index('id="bazinAutoSearchField"')]
        self.assertIn('value="acao"', bazin)
        self.assertIn('value="fii"', bazin)
        self.assertNotIn('value="etf"', bazin)
        self.assertNotIn('function calculateBazin(){', HTML)
        self.assertNotIn('function calculateGraham(){', HTML)

    def test_selected_asset_cards_have_fixed_height_and_five_equal_cells(self):
        self.assertIn('.valuation-auto-result{grid-template-columns:repeat(5,minmax(0,1fr))}', HTML)
        self.assertIn('.valuation-auto-summary{box-sizing:border-box;min-width:0;min-height:76px;height:76px', HTML)
        self.assertIn('setCalculatorSelectedAssetName(method);', HTML)

    def test_ranking_rows_have_stable_geometry_and_page_icon_is_not_emoji(self):
        self.assertIn('function safeAssetRankingLogo(value)', HTML)
        self.assertIn('function assetRankingLogoMarkup(ticker,type,explicitLogo', HTML)
        self.assertIn('.asset-ranking-item{box-sizing:border-box!important;grid-template-columns:28px 40px', HTML)
        nav = HTML[HTML.index('<nav class="nav" id="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav" id="nav"'))]
        self.assertIn('class="nav-page-icon"', nav)
        self.assertNotIn('🏆', nav)

    def test_indices_and_commodities_have_distinct_theme_aware_icon_styles(self):
        self.assertIn('market-overview-icon-tile--index', HTML)
        self.assertIn('market-overview-icon-tile--commodity', HTML)
        self.assertIn('filter:brightness(0) invert(.84)', HTML)
        icon = (ROOT / 'app' / 'static' / 'market' / 'indices.svg').read_text(encoding='utf-8')
        self.assertNotIn('<rect', icon)

    def test_favorites_metric_tiles_are_content_sized(self):
        self.assertIn('.favorites-asset-list>.favorite-asset-card:not(.favorite-result-card) .favorite-metric{height:auto!important;min-height:48px!important;max-height:52px!important', HTML)

    def test_version_metadata_is_7_0_15(self):
        self.assertEqual((ROOT / 'VERSION').read_text(encoding='utf-8').strip(), CURRENT_VERSION)
        compose = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        self.assertIn(f'version: "{CURRENT_VERSION}"', compose)
        status = json.loads((ROOT / 'app/static/vendor/chartjs-build-status.json').read_text(encoding='utf-8'))
        self.assertEqual(status['application_version'], CURRENT_VERSION)


if __name__ == '__main__':
    unittest.main()
