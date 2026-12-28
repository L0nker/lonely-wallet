from pathlib import Path


def test_proventos_tables_keep_their_standard_structure():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    page_start = source.index('<section id="page-proventos"')
    page_end = source.index('<section id="page-patrimonio"', page_start)
    page = source[page_start:page_end]

    assert 'id="provMonthlyRows"' in page
    assert 'id="provRows"' in page
    assert 'class="toolbar my-provents-toolbar"' in page
    assert "prov-monthly-tablewrap" not in page
    assert "my-provents-tablewrap" not in page


def test_all_mobile_table_wrappers_share_the_card_content_inset():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    marker = "/* No mobile, todos os contêineres de tabela usam o mesmo recuo interno dos filtros."
    start = source.index(marker)
    end = source.index("</style>", start)
    css = source[start:end]

    assert "@media(max-width:760px)" in css
    assert "body .panel > .tablewrap" in css
    assert "body .panel .tablewrap" in css
    assert "body .tablewrap" in css
    assert "body .table-responsive" in css
    assert "width:100%!important" in css
    assert "max-width:100%!important" in css
    assert "margin-left:0!important" in css
    assert "margin-right:0!important" in css
    assert "overflow-x:auto!important" in css
    assert "width:calc(100% + 26px)" not in css
    assert "width:calc(100% + 22px)" not in css


def test_mobile_table_columns_keep_horizontal_scroll_and_minimum_widths():
    source = Path("app/templates/index.html").read_text(encoding="utf-8")
    assert ".tablewrap table.data" in source
    assert "width: max-content !important" in source
    assert "overflow-x: auto !important" in source
