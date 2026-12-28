"""Ensure tables inside cards use the full inner card width."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_panel_tables_extend_to_the_card_inner_edges_like_operation_group_tables():
    start = HTML.rindex("/* Tabelas de cards comuns ocupam toda a largura")
    end = HTML.index("</style>", start)
    css = HTML[start:end]

    assert ".panel > .tablewrap{" in css
    assert "width:calc(100% + 34px)!important;" in css
    assert "margin-left:-17px!important;" in css
    assert "margin-right:-17px!important;" in css
    assert "border-radius:0!important;" in css

    # O contêiner das tabelas continua dentro do card e mantém o scroll horizontal.
    assert ".tablewrap{overflow:auto}" in HTML
    assert ".tablewrap:has(> table), .tablewrap:has(table.data)" in HTML
    assert ".operation-group .tablewrap { overflow-x: auto !important; }" in HTML


def test_panel_table_edge_spacing_matches_each_panel_padding_breakpoint():
    start = HTML.rindex("/* Tabelas de cards comuns ocupam toda a largura")
    end = HTML.index("</style>", start)
    css = HTML[start:end]

    assert "@media(min-width:1200px)" in css
    assert "width:calc(100% + 38px)!important;" in css
    assert "margin-left:-19px!important;" in css
    assert "@media(max-width:760px)" in css
    assert "width:calc(100% + 26px)!important;" in css
    assert "margin-left:-13px!important;" in css
    assert "@media(max-width:560px)" in css
    assert "width:calc(100% + 22px)!important;" in css
    assert "margin-left:-11px!important;" in css


def test_launch_and_proventos_tables_keep_their_existing_cards_and_controls():
    launch = HTML[HTML.index('<section id="page-lancamentos"'):HTML.index('</section>', HTML.index('<section id="page-lancamentos"'))]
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
