from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
COMPOSE = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")


class RetiredAssetResearchPageTests(unittest.TestCase):
    def test_consulta_de_ativos_page_and_navigation_are_removed(self):
        nav = HTML[HTML.index('<nav class="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav"')) + 6]
        self.assertNotIn('data-page="consulta-ativos"', nav)
        self.assertNotIn('Consulta de ativos', nav)
        self.assertNotIn('id="page-consulta-ativos"', HTML)
        self.assertNotIn("'consulta-ativos':'Consulta de ativos'", HTML)
        self.assertNotIn('initStockResearchUi();', HTML)

    def test_investidor10_header_shortcut_is_removed_and_asset_links_are_preserved(self):
        brand = HTML[HTML.index('<div class="brand">'):HTML.index('id="topActions"', HTML.index('<div class="brand">'))]
        self.assertIn('id="walletPicker"', brand)
        self.assertNotIn('class="investidor10-link"', brand)
        self.assertIn('mobileAddOperationButton', brand)
        self.assertIn('function investidor10AssetUrl(ticker,type)', HTML)

    def test_portfolio_and_proventos_links_to_investidor10_are_preserved(self):
        self.assertIn('function investidor10AssetUrl(ticker,type)', HTML)
        self.assertIn('investidor10AssetUrl(i.ticker,i.tipo)', HTML)
        self.assertIn('investidor10AssetUrl(item.ticker,item.tipo)', HTML)
        proventos_start = HTML.index('function renderProventosDashboard')
        proventos_end = HTML.index('let myProvPeriod=', proventos_start)
        proventos = HTML[proventos_start:proventos_end]
        self.assertIn('investidor10AssetUrl(ticker,assetType)', proventos)
        self.assertIn('target="_blank" rel="noopener noreferrer"', proventos)

    def test_other_pages_remain_in_navigation(self):
        nav = HTML[HTML.index('<nav class="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav"')) + 6]
        for page in ('resumo', 'proventos', 'patrimonio', 'lancamentos', 'distribuicao', 'rankings'):
            self.assertIn(f'data-page="{page}"', nav)
        for page in ('indices', 'moedas', 'commodities', 'apis', 'seguranca'):
            self.assertNotIn(f'data-page="{page}"', nav)
        self.assertNotIn('data-page="favoritos"', nav)
        self.assertNotIn('data-page="calculadora"', nav)
        self.assertIn('id="favoritesShortcut"', HTML)
        self.assertNotIn('id="calculatorShortcut"', HTML)
        self.assertIn('favorites-calculator-shortcut', HTML)

    def test_old_asset_query_does_not_break_page_fallback(self):
        self.assertIn("const legacyCalculatorRoute=name==='calculadora';if(legacyCalculatorRoute)name='favoritos';", HTML)
        self.assertIn("const initialPage=params.get('page');if(initialPage)showPage(initialPage,'none',params.get('tab'));", HTML)
        self.assertIn("const legacyApiRoute=name==='apis';if(legacyApiRoute)name='seguranca';", HTML)
        self.assertIn("if(legacyMarketPageTabs[name]){requestedMarketTab=legacyMarketPageTabs[name];name='rankings';}", HTML)

    def test_readme_and_version_metadata_describe_the_shortcut(self):
        version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        self.assertTrue(version)
        self.assertIn(f'version: "{version}"', COMPOSE)
        self.assertIn(f'v={version}', COMPOSE)
        self.assertNotIn('Destaques da versão', README)
        self.assertNotIn('Atalho Investidor10', README)
        self.assertNotIn('### 7. Consulta de ativos', README)


def test_market_overview_escapes_external_currency_variation_source_in_footer():
    template = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    assert "escapeHTML(item.variacao_fonte||'Investidor10')" in template
    assert "12M salvo · '+(item.variacao_fonte||'Investidor10')" not in template


if __name__ == '__main__':
    unittest.main()


def test_market_overview_escapes_external_currency_variation_source_in_footer():
    template = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    assert "escapeHTML(item.variacao_fonte||'Investidor10')" in template
    assert "12M salvo · '+(item.variacao_fonte||'Investidor10')" not in template
