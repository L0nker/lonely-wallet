from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_automatic_calculator_selected_asset_name_links_to_investidor10():
    helper = HTML[HTML.index("function setCalculatorSelectedAssetName(method)"):
                  HTML.index("const calculatorAutoState=")]
    assert "investidor10AssetUrl(selected.ticker,selected.tipo)" in helper
    assert "target='_blank'" in helper
    assert "rel='noopener noreferrer'" in helper
    assert "data-hint" not in helper
    assert "title=" not in helper
    assert "showVariationMoneyTooltip" not in helper
    assert "setCalculatorSelectedAssetName(method);" in HTML
    assert 'id="bazinDividends"' not in HTML and 'id="grahamLpa"' not in HTML
