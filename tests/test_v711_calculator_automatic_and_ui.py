from pathlib import Path
import ast

from app.market_overview import parse_favorite_asset_calculator_data
from app.stock_data import calculate_bazin

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_investidor10_calculator_parser_extracts_lpa_vpa_and_cash_history():
    source = """
    <main><div>LPA 4,20</div><div>VPA 22,50</div>
    <h2>Histórico de Dividendos</h2><table>
      <tr><td>Dividendos</td><td>10/03/2025</td><td>20/03/2025</td><td>0,35</td></tr>
      <tr><td>JSCP</td><td>10/09/2024</td><td>20/09/2024</td><td>0,20</td></tr>
      <tr><td>Rend. Trib.</td><td>10/10/2025</td><td>20/10/2025</td><td>0,15</td></tr>
      <tr><td>Amortização</td><td>02/02/2025</td><td>15/02/2025</td><td>0,10</td></tr>
    </table><h2>Radar de Dividendos</h2></main>
    """
    result = parse_favorite_asset_calculator_data(source, "acao")
    assert result["metrics"]["lpa"] == 4.20
    assert result["metrics"]["vpa"] == 22.50
    assert len(result["dividends"]) == 4
    assert result["dividends"][0]["date"] == "2025-03-20"
    assert result["dividends"][1]["type"] == "jscp"


def test_bazin_accepts_jscp_and_taxable_income_but_excludes_amortization():
    events = [
        {"type": "dividendos", "date": "2025-03-20", "value": 0.35},
        {"type": "jscp", "date": "2024-09-20", "value": 0.20},
        {"type": "rend. trib.", "date": "2025-10-20", "value": 0.15},
        {"type": "amortizacao", "date": "2025-02-15", "value": 0.10},
    ]
    result = calculate_bazin(events, 6, reference_date="2026-12-02")
    assert result["available"] is True
    assert result["event_count"] == 3
    assert result["years"]["2025"] == 0.50
    assert result["years"]["2024"] == 0.20


def test_automatic_calculators_have_independent_typeaheads_and_explicit_sources():
    for method in ("bazin", "graham"):
        assert f'id="{method}AutoPanel"' in HTML
        assert f'id="{method}AutoSearch"' in HTML
        assert f'id="{method}AutoSuggestions"' in HTML
        assert 'selectCalculatorAsset(${jsArg(method)}' in HTML and 'function selectCalculatorAsset(method,tipo,ticker,nome)' in HTML
    assert "'/api/ativos/busca?q='" in HTML
    assert "'/api/calculadora/automatico?'" in HTML
    assert "Investidor10 e verificando APIs" in HTML
    assert "updateCalculatorAutomaticResult('bazin')" in HTML


def test_automatic_endpoint_uses_investidor10_first_then_brapi_and_yahoo_for_missing_fields():
    tree = ast.parse(MAIN)
    endpoint = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "calculator_automatic_data")
    source = ast.get_source_segment(MAIN, endpoint)
    assert source.index("_calculator_investidor10_page_data(tipo, symbol)") < source.index("_calculator_brapi_fallback(tipo, symbol")
    assert "_yahoo_market_detail(tipo, yahoo_symbol, '5y')" in source
    assert "_merge_calculator_dividend_events" in source
    assert "coverage_complete" in source
    assert "_merge_missing_market_fields(quote, brapi_quote)" in source


def test_brapi_fallback_includes_fii_dividends_and_equity_fundamentals():
    tree = ast.parse(MAIN)
    helper = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_calculator_brapi_fallback")
    source = ast.get_source_segment(MAIN, helper)
    assert "v2/fii/dividends" in source
    assert "_fetch_brapi_dividend_events('acao'" in source
    assert "defaultKeyStatistics" in source
    assert "v2/stocks/statistics" in source
    assert "mode': 'current'" in source
    assert "dividends" in source
    assert "cache_ttl=12 * 3600" in source


def test_favorites_tooltip_text_cursor_and_index_icon_filter_are_corrected():
    helper_start = HTML.index("function favoriteInvestidor10NameMarkup(")
    helper_end = HTML.index("function favoritePriceMarkup(", helper_start)
    helper = HTML[helper_start:helper_end]
    assert "const hint=name;" in helper
    assert "Nome completo:" not in helper
    assert ".favorite-investidor10-name{cursor:pointer}.favorite-asset-name{cursor:default}" in HTML
    icon_style = HTML[HTML.index(".market-overview-icon-tile img{", HTML.index("<style id=\"v7-0-11-calculators-favorites-and-market-icon-standard\">")): ]
    icon_style = icon_style[:icon_style.index("}") + 1]
    assert "filter:none!important" in icon_style
    assert "brightness(0) invert(1)" not in icon_style


def test_calculator_section_is_inside_favorites_after_the_market_pages():
    nav_start = HTML.index('<nav class="nav" id="nav"')
    nav_end = HTML.index('</nav>', nav_start)
    nav = HTML[nav_start:nav_end]
    assert 'data-page="calculadora"' not in nav
    assert 'id="favoritesShortcut"' in HTML and 'id="calculatorShortcut"' not in HTML and 'favorites-calculator-shortcut' in HTML
    assert HTML.index('id="page-commodities"') < HTML.index('id="page-favoritos"') < HTML.index('id="favoritesCalculatorSection"')
    assert 'id="page-calculadora"' not in HTML


def test_calculator_history_merge_deduplicates_payment_even_when_record_date_differs():
    tree = ast.parse(MAIN)
    helper = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_merge_calculator_dividend_events")
    source = ast.get_source_segment(MAIN, helper)
    namespace = {}
    exec(compile(ast.Module(body=[helper], type_ignores=[]), "<merge-helper>", "exec"), {
        "unicodedata": __import__("unicodedata"),
        "normalize_stock_date": lambda value: str(value)[:10] if value else None,
        "finite_number": lambda value: float(value) if value is not None else None,
    }, namespace)
    merge = namespace[helper.name]
    merged = merge(
        [{"type": "Dividendos", "date": "2025-06-20", "record_date": "2025-04-16", "value": 0.35}],
        [{"type": "Cash Dividend", "date": "2025-06-20", "record_date": None, "value": 0.35}],
    )
    assert len(merged) == 1
    distinct = merge(
        [{"type": "Dividendos", "date": "2025-06-20", "value": 0.35}],
        [{"type": "JCP", "date": "2025-06-20", "value": 0.35}],
    )
    assert len(distinct) == 2


def test_investidor10_fii_parser_accepts_historico_de_proventos_heading():
    source = """
    <main><h2>Histórico de Proventos</h2><table>
      <tr><td>Rendimentos</td><td>30/09/2026</td><td>14/10/2026</td><td>1,17</td></tr>
      <tr><td>Rend. Trib.</td><td>31/08/2026</td><td>14/09/2026</td><td>0,95</td></tr>
    </table><h2>Indicadores Fundamentalistas</h2></main>
    """
    result = parse_favorite_asset_calculator_data(source, "fii")
    assert len(result["dividends"]) == 2
    assert result["dividends"][0]["record_date"] == "2026-09-30"
    assert result["dividends"][0]["paymentDate"] == "2026-10-14"
    assert result["dividends"][1]["value"] == 0.95


def test_investidor10_dividend_history_parser_accepts_currency_prefixed_values_and_full_jcp_label():
    source = """
    <main><h2>Histórico de Dividendos</h2><table>
      <tr><td>Juros sobre Capital Próprio</td><td>21/08/2026</td><td>21/12/2026</td><td>R$ 0,20</td></tr>
      <tr><td>Dividendos</td><td>07/12/2026</td><td>23/12/2026</td><td>R$ 1,21</td></tr>
    </table><h2>Radar de Proventos</h2></main>
    """
    result = parse_favorite_asset_calculator_data(source, "acao")
    assert len(result["dividends"]) == 2
    assert result["dividends"][0]["type"] == "juros sobre capital proprio"
    assert result["dividends"][0]["value"] == 0.20
    assert result["dividends"][1]["value"] == 1.21


def test_investidor10_fii_page_with_ticker_dividendos_heading_is_parsed():
    source = """
    <main><h2>HGRU11 Dividendos</h2>
      <div>HGRU11 pagou o total de R$ 11,90 nos últimos 12 meses.</div>
      <div>tipo | data com | pagamento | valor</div>
      <div>Dividendos | 30/11/2026 | 14/12/2026 | 0,95000000</div>
      <div>Dividendos | 30/10/2026 | 16/11/2026 | 0,95000000</div>
      <h2>Radar de Dividendos</h2>
    </main>
    """
    result = parse_favorite_asset_calculator_data(source, "fii")
    assert len(result["dividends"]) == 2
    assert result["dividends"][0]["record_date"] == "2026-11-30"
    assert result["dividends"][0]["paymentDate"] == "2026-12-14"
    assert result["dividends"][0]["value"] == 0.95
