from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


class StockResearchPageContractTests(unittest.TestCase):
    def test_navigation_places_stock_page_before_apis(self):
        nav = re.search(r'<nav class="nav".*?</nav>', HTML, re.S).group(0)
        self.assertLess(nav.index('data-page="acoes"'), nav.index('data-page="apis"'))
        self.assertIn('id="page-acoes"', HTML)

    def test_stock_page_has_quote_history_fundamentals_and_dividends_sections(self):
        for marker in (
            'id="stockSearchInput"',
            'id="stockQuoteStats"',
            'id="stockHistoryChart"',
            'id="stockIndicators"',
            'id="stockProfile"',
            'id="stockFinancials"',
            'id="stockDividendsBody"',
        ):
            self.assertIn(marker, HTML)

    def test_fundamentals_are_grouped_like_reference_sections(self):
        for group in ("Valuation", "Eficiência", "Rentabilidade", "Dividendos", "Endividamento", "Crescimento"):
            self.assertIn(f"['{group}',[", HTML)

    def test_stock_endpoint_validates_ticker_and_range(self):
        self.assertIn("@app.route('/api/acoes/<ticker>')", MAIN)
        self.assertIn("re.fullmatch(r'[A-Z0-9]{4,10}', symbol)", MAIN)
        self.assertIn("allowed_periods", MAIN)
        self.assertIn("normalize_stock_payload", MAIN)

    def test_brapi_token_remains_server_side(self):
        start = MAIN.index("@app.route('/api/acoes/<ticker>')")
        end = MAIN.index("@app.route('/api/distribuicao'", start)
        route = MAIN[start:end]
        self.assertIn("_brapi_token()", route)
        self.assertIn("Authorization", route)

    def test_daily_quote_change_is_not_rescaled_as_a_fundamental_ratio(self):
        self.assertIn("stockFmtNumber(change,2)+'%'", HTML)
        self.assertIn("stockFmtPercent(value)", HTML)

    def test_mobile_layout_styles_are_present(self):
        self.assertIn(".stock-detail-layout", HTML)
        self.assertIn("@media(max-width:620px)", HTML)
        self.assertIn(".stock-quote-stats", HTML)

    def test_readme_documents_source_plan_limits_and_no_recommendation(self):
        self.assertIn("### 7. Consulta de ações", README)
        self.assertIn("plano", README.lower())
        self.assertIn("não constituem recomendação de compra ou venda", README.lower())
        self.assertIn("Indicadores fundamentalistas organizados em Valuation, Eficiência, Rentabilidade, Dividendos, Endividamento e Crescimento", README)


if __name__ == "__main__":
    unittest.main()
