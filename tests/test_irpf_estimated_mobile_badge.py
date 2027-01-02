from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_irpf_does_not_render_estimated_badges_in_income_tables():
    income_start = HTML.index("function irIncomeBlocks(d,rows){")
    income_end = HTML.index("function irOtherSales(d,group,title){", income_start)
    income_renderer = HTML[income_start:income_end]
    assert "ir-income-estimated" not in income_renderer
    assert "Estimado</span>" not in income_renderer
    assert "r.estimado?" not in income_renderer


def test_irpf_tables_reuse_the_standard_lancamentos_data_table_markup():
    builder_start = HTML.index("function irTable(head,rows,empty,kind='summary'){")
    builder_end = HTML.index("\nfunction irAssetKey(", builder_start)
    builder = HTML[builder_start:builder_end]
    assert '<div class="tablewrap ir-tablewrap"><table class="data ir-table-' in builder
    assert '<thead><tr>' in builder
    assert 'scope="col"' in builder
    assert "ir-table-header-row" not in builder
    assert "ir-data " not in builder


def test_irpf_header_is_a_continuous_full_width_band_with_lancamentos_colors():
    style_start = HTML.index('<style id="irpf-table-lancamentos-parity">')
    style_end = HTML.index("</style>", style_start)
    style = HTML[style_start:style_end]
    assert "background:var(--panel2)!important" in style
    assert "border-collapse:collapse!important" in style
    assert "#page-imposto .ir-tablewrap>table.data>thead{" in style
    assert "#page-imposto .ir-tablewrap>table.data>thead>tr{" in style
    assert "#page-imposto .ir-tablewrap>table.data>thead>tr>th{" in style
    assert "background:transparent!important" not in style
    assert "irpf-full-width-table-headers" not in HTML


def test_irpf_mobile_tables_keep_the_header_and_scroll_inside_the_wrapper():
    style_start = HTML.index('<style id="irpf-table-lancamentos-parity">')
    style_end = HTML.index("</style>", style_start)
    style = HTML[style_start:style_end]
    assert "min-width:980px!important" in style
    assert "min-width:1000px!important" in style
    assert "overflow-x:auto!important" in style
    assert "width:100%!important" in style
    assert "#page-imposto table.data thead{display:none}" not in style


def test_irpf_income_description_keeps_its_normal_table_cell():
    income_start = HTML.index("function irIncomeBlocks(d,rows){")
    income_end = HTML.index("function irOtherSales(d,group,title){", income_start)
    income_renderer = HTML[income_start:income_end]
    assert 'class="ir-text"><span class="ir-private">' in income_renderer
    assert "Descrição do ano-base" in income_renderer
    assert "ir-income-estimated" not in income_renderer


def test_all_irpf_tables_share_the_same_full_width_table_renderer():
    builder_start = HTML.index("function irTable(head,rows,empty,kind='summary'){")
    builder_end = HTML.index("\nfunction irAssetKey(", builder_start)
    builder = HTML[builder_start:builder_end]
    assert "ir-table-" in builder
    for kind in ("income", "monthly", "summary", "criteria"):
        assert f"'{kind}'" in builder or "kind" in builder
    assert "irTable(['Fonte Pagadora'" in HTML
    assert ",'','income')" in HTML
    assert "'monthly')" in HTML
    assert ",'','summary')" in HTML
    assert ",'','criteria')" in HTML


def test_irpf_declared_switch_has_no_visible_label_and_remains_accessible():
    start = HTML.index("function irCheck(key,value,showChanged=true){")
    end = HTML.index("\nconst IR_INCOME_NAMES", start)
    helper = HTML[start:end]

    assert 'Declarado' not in helper
    assert 'aria-label="${label}"' in helper
    assert 'title="${label}"' in helper
    assert "toggleIRDeclared(this)" in helper


def test_irpf_month_switch_sits_to_the_right_of_the_month():
    start = HTML.index("function irMonthlyTable(d,group,sheet){")
    end = HTML.index("\nconst irSearched", start)
    renderer = HTML[start:end]

    assert 'class="ir-month-cell"' in renderer
    assert "irCheck(saleKey,sale.resultado,false)" in renderer
    assert "O valor mudou: confira de novo" in renderer
    assert "monthly:[9,11,13,12,13,8,14,20]" in HTML

    style_start = HTML.index('<style id="irpf-table-lancamentos-parity">')
    style_end = HTML.index("</style>", style_start)
    style = HTML[style_start:style_end]
    assert "#page-imposto table.data td .ir-month-cell{" in style
    assert "justify-content:space-between!important" in style
    assert "#page-imposto table.data td .ir-month-cell>.ir-check{" in style


def test_irpf_mobile_table_margins_match_launch_asset_group_tables():
    style_start = HTML.index('<style id="irpf-table-lancamentos-parity">')
    style_end = HTML.index("</style>", style_start)
    style = HTML[style_start:style_end]

    assert "width:calc(100% + var(--ir-gap) + var(--ir-gap) - 32px)!important" in style
    assert "max-width:calc(100% + var(--ir-gap) + var(--ir-gap) - 32px)!important" in style
    assert "margin:0 calc(16px - var(--ir-gap)) 16px!important" in style
