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

    def test_investidor10_button_is_next_to_wallet_picker_and_opens_official_site(self):
        brand = HTML[HTML.index('<div class="brand">'):HTML.index('id="topActions"', HTML.index('<div class="brand">'))]
        self.assertIn('id="walletPicker"', brand)
        self.assertIn('class="investidor10-link"', brand)
        self.assertIn('href="https://investidor10.com.br/"', brand)
        self.assertIn('target="_blank" rel="noopener noreferrer"', brand)
        self.assertIn('Investidor10', brand)
        self.assertLess(brand.index('id="walletPicker"'), brand.index('class="investidor10-link"'))

    def test_portfolio_and_proventos_links_to_investidor10_are_preserved(self):
        self.assertIn('function investidor10AssetUrl(ticker,type)', HTML)
        self.assertIn('investidor10AssetUrl(i.ticker,i.tipo)', HTML)
        self.assertIn('investidor10AssetUrl(item.ticker,item.tipo)', HTML)
        proventos_start = HTML.index('function renderProventosDashboard')
        proventos_end = HTML.index('let myProvPeriod=', proventos_start)
        proventos = HTML[proventos_start:proventos_end]
        self.assertIn('investidor10AssetUrl(ticker,assetType)', proventos)
        self.assertIn('target="_blank" rel="noopener noreferrer"', proventos)

    def test_shortcut_has_mobile_and_keyboard_focus_styles(self):
        css = HTML[HTML.index('<style id="v6-1-30-investidor10-shortcut">'):HTML.index('</style>', HTML.index('<style id="v6-1-30-investidor10-shortcut">'))]
        self.assertIn('@media(max-width:760px)', css)
        self.assertIn('@media(max-width:380px)', css)
        self.assertIn(':focus-visible', css)

    def test_pages_are_grouped_under_rankings_and_settings_navigation(self):
        nav = HTML[HTML.index('<nav class="nav"'):HTML.index('</nav>', HTML.index('<nav class="nav"')) + 6]
        for page in ('resumo', 'proventos', 'patrimonio', 'lancamentos', 'distribuicao', 'rankings'):
            self.assertIn(f'data-page="{page}"', nav)
        for retired in ('indices', 'moedas', 'commodities', 'apis', 'seguranca'):
            self.assertNotIn(f'data-page="{retired}"', nav)
        tabs = HTML[HTML.index('<div class="market-workspace-tabs"'):HTML.index('</div>', HTML.index('<div class="market-workspace-tabs"'))]
        ordered = ['data-market-workspace-tab="rankings"', 'data-market-workspace-tab="commodities"',
                   'data-market-workspace-tab="moedas"', 'data-market-workspace-tab="indices"']
        self.assertEqual([tabs.index(item) for item in ordered], sorted(tabs.index(item) for item in ordered))
        self.assertIn('id="settingsShortcut"', HTML)
        self.assertIn('id="favoritesShortcut"', HTML)
        self.assertNotIn('id="calculatorShortcut"', HTML)
        self.assertIn('favorites-calculator-shortcut', HTML)
        self.assertIn('id="settingsApiSection"', HTML)

    def test_old_asset_and_page_queries_redirect_to_current_workspaces(self):
        self.assertIn("const legacyCalculatorRoute=name==='calculadora';if(legacyCalculatorRoute)name='favoritos';", HTML)
        self.assertIn("const legacySettingsRoute=['apis','configuracoes'].includes(name)", HTML)
        self.assertIn("if(['commodities','moedas','indices'].includes(name))", HTML)
        self.assertIn("const legacyPages=new Set(['calculadora','apis','configuracoes','commodities','moedas','indices'])", HTML)
        self.assertIn("window.history.replaceState({page:name,market:legacyMarketRoute||''},'',canonicalTarget)", HTML)

    def test_readme_and_version_metadata_describe_the_shortcut(self):
        version = (ROOT / 'VERSION').read_text(encoding='utf-8').strip()
        self.assertTrue(version)
        self.assertIn(f'version: "{version}"', COMPOSE)
        self.assertIn(f'v={version}', COMPOSE)
        self.assertNotIn('Destaques da versão', README)
        self.assertIn('Atalho Investidor10', README)
        self.assertNotIn('### 7. Consulta de ativos', README)


if __name__ == '__main__':
    unittest.main()
