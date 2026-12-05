from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(text, start, end):
    a = text.index(start)
    b = text.index(end, a + len(start))
    return text[a:b]


def test_rankings_explanation_is_immediately_below_main_heading():
    panel = block_after(
        HTML,
        '<div id="marketHubPanel-rankings"',
        '<div id="page-commodities"',
    )
    heading = panel.index("<h1>Rankings de ativos</h1>")
    note = panel.index("<h2>Sobre os rankings</h2>")
    controls = panel.index('class="asset-rankings-toolbar"')
    assert heading < note < controls


def test_commodities_explanation_is_below_heading_before_market_controls():
    panel = block_after(
        HTML,
        '<div id="page-commodities"',
        '<div id="page-moedas"',
    )
    heading = panel.index("<h1>Commodities</h1>")
    note = panel.index("<h2>Mercado de Commodities</h2>")
    controls = panel.index('class="market-overview-toolbar"')
    assert heading < note < controls


def test_currencies_explanation_is_below_heading_before_market_controls():
    panel = block_after(
        HTML,
        '<div id="page-moedas"',
        '<div id="page-indices"',
    )
    heading = panel.index("<h1>Moedas</h1>")
    note = panel.index("<h2>Cotações de moedas</h2>")
    controls = panel.index('class="market-overview-toolbar"')
    assert heading < note < controls


def test_indices_explanation_is_below_heading_before_market_controls():
    panel = block_after(
        HTML,
        '<div id="page-indices"',
        '<section id="page-lancamentos"',
    )
    heading = panel.index("<h1>Índices</h1>")
    note = panel.index("<h2>Índices financeiros</h2>")
    controls = panel.index('class="market-overview-toolbar"')
    assert heading < note < controls


def test_explanation_panels_remain_unique():
    for title in (
        "Sobre os rankings",
        "Mercado de Commodities",
        "Cotações de moedas",
        "Índices financeiros",
    ):
        assert HTML.count(f"<h2>{title}</h2>") == 1
