"""Ensure tables inside cards use the full inner card width on desktop and align in mobile."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def _table_layout_css():
    start = HTML.rindex("/* Tabelas ocupam a largura interna dos cards no desktop. */")
    end = HTML.index("</style>", start)
    return HTML[start:end]


def test_panel_tables_extend_to_the_card_inner_edges_on_desktop():
    css = _table_layout_css()

    assert ".panel > .tablewrap{" in css
    assert "width:calc(100% + 34px)!important;" in css
    assert "margin-left:-17px!important;" in css
    assert "margin-right:-17px!important;" in css
    assert "border-radius:0!important;" in css
    assert "@media(min-width:1200px)" in css
    assert "width:calc(100% + 38px)!important;" in css


def test_all_mobile_table_wrappers_align_with_the_inner_card_content():
    css = _table_layout_css()

    assert "@media(max-width:760px)" in css
    assert "body .panel > .tablewrap" in css
    assert "body .panel .tablewrap" in css
    assert "body .tablewrap" in css
    assert "body .table-responsive" in css
    assert "width:100%!important" in css
    assert "max-width:100%!important" in css
    assert "min-width:0!important" in css
    assert "margin-left:0!important" in css
    assert "margin-right:0!important" in css
    assert "overflow-x:auto!important" in css
    assert "width:calc(100% + 26px)" not in css
    assert "width:calc(100% + 22px)" not in css

    # Existing table-level rules preserve wide columns and horizontal scrolling.
    assert ".tablewrap:has(> table), .tablewrap:has(table.data)" in HTML
    assert "width: max-content !important" in HTML
    assert ".operation-group .tablewrap { overflow-x: auto !important; }" in HTML


def test_launch_and_proventos_tables_keep_their_existing_cards_and_controls():
    launch_start = HTML.index('<section id="page-lancamentos"')
    launch_end = HTML.index('</section>', launch_start)
    launch = HTML[launch_start:launch_end]
    proventos_start = HTML.index('<section id="page-proventos"')
    proventos_end = HTML.index('</section>', proventos_start)
    proventos = HTML[proventos_start:proventos_end]

    assert '<div class="panel section"><div class="panelhead"><h2>Consolidação mensal</h2>' in launch
    assert '<div class="tablewrap"><table class="data">' in launch
    assert 'id="launchConsolidationRows"' in launch

    assert 'id="provMonthlyRows"' in proventos
    assert 'id="provRows"' in proventos
    assert 'id="provMonthlyHistoryPagination"' in proventos
    assert 'id="myProvPagination"' in proventos
