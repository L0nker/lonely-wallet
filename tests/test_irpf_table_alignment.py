"""IRPF tables must share the card-edge and mobile inset used by Lançamentos."""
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


def test_irpf_desktop_table_edges_follow_the_card_padding():
    margins = _irpf_spacing_css()
    table = _irpf_table_css()

    assert "#page-imposto{--ir-gap:17px}" in margins
    assert "@media(min-width:1200px){" in margins
    assert "#page-imposto{--ir-gap:19px}" in margins
    assert "@media(max-width:1100px){" in margins
    assert "#page-imposto{--ir-gap:13px}" in margins
    assert "width:calc(100% + var(--ir-gap) + var(--ir-gap))!important;" in table
    assert "margin-left:calc(0px - var(--ir-gap))!important;" in table
    assert "margin-right:calc(0px - var(--ir-gap))!important;" in table


def test_irpf_mobile_table_uses_the_same_16px_outer_inset_as_launch_groups():
    table = _irpf_table_css()
    launch_start = HTML.index("#operationGroups .operation-group > .tablewrap{")
    launch_end = HTML.index("}", launch_start)
    launch = HTML[launch_start:launch_end]

    assert "@media(max-width:760px)" in table
    assert "width:calc(100% + var(--ir-gap) + var(--ir-gap) - 32px)!important;" in table
    assert "max-width:calc(100% + var(--ir-gap) + var(--ir-gap) - 32px)!important;" in table
    assert "margin:0 calc(16px - var(--ir-gap)) 16px!important;" in table
    assert "width:calc(100% - 32px)!important;" in launch
    assert "margin:0 16px 16px!important;" in launch


def test_irpf_table_scroll_and_readable_minimum_widths_are_preserved():
    table = _irpf_table_css()

    assert "overflow-x:auto!important;" in table
    assert "-webkit-overflow-scrolling:touch;" in table
    assert "min-width:980px!important" in table
    assert "min-width:1000px!important" in table
    assert "min-width:560px!important" in table
    assert "min-width:620px!important" in table
