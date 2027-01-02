"""As tabelas do IRPF têm a mesma margem dos títulos, dos dois lados."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def _irpf_spacing_css():
    start = HTML.index('<style id="ir-margens">')
    end = HTML.index("</style>", start)
    return HTML[start:end]


def _irpf_table_css():
    start = HTML.index('<style id="irpf-table-lancamentos-parity">')
    end = HTML.index("</style>", start)
    return HTML[start:end]


def test_irpf_desktop_table_edges_follow_the_heading_inset():
    margins = _irpf_spacing_css()
    table = _irpf_table_css()

    assert "#page-imposto{--ir-gap:17px}" in margins
    assert "@media(min-width:1200px){" in margins
    assert "#page-imposto{--ir-gap:19px}" in margins
    assert "@media(max-width:1100px){" in margins
    assert "#page-imposto{--ir-gap:13px}" in margins
    assert "width:100%!important;" in table
    assert "margin-left:0!important;" in table
    assert "margin-right:0!important;" in table
    assert "calc(0px - var(--ir-gap))" not in table


def test_irpf_mobile_table_keeps_the_heading_inset():
    table = _irpf_table_css()

    assert "@media(max-width:760px)" in table
    assert "margin:0 0 16px!important;" in table
    assert "- 32px" not in table


def test_irpf_table_scroll_and_readable_minimum_widths_are_preserved():
    table = _irpf_table_css()

    assert "overflow-x:auto!important;" in table
    assert "-webkit-overflow-scrolling:touch;" in table
    assert "min-width:980px!important" in table
    assert "min-width:1000px!important" in table
    assert "min-width:560px!important" in table
    assert "min-width:620px!important" in table
