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


def test_irpf_tables_keep_full_headers_and_aligned_columns_on_mobile():
    css_start = HTML.index("#page-imposto .ir-tablewrap")
    css_end = HTML.index("</style>", css_start)
    irpf_css = HTML[css_start:css_end]
    assert "#page-imposto .ir-data{width:100%;table-layout:fixed;" in irpf_css
    assert "#page-imposto .ir-data thead th{background:var(--panel2)}" in irpf_css
    assert "#page-imposto .ir-data-income th:nth-child(6)" in irpf_css
    assert "#page-imposto .ir-data-monthly{min-width:1000px}" in irpf_css
    assert "#page-imposto table.data thead{display:none}" not in irpf_css
    assert "#page-imposto table.data td.ir-text{display:block!important" not in irpf_css


def test_irpf_income_description_uses_normal_table_cell_on_mobile():
    income_start = HTML.index("function irIncomeBlocks(d,rows){")
    income_end = HTML.index("function irOtherSales(d,group,title){", income_start)
    income_renderer = HTML[income_start:income_end]
    assert 'class="ir-text"><span class="ir-private">' in income_renderer
    assert "Descrição do ano-base" in income_renderer
    assert "ir-income-estimated" not in income_renderer


def test_all_irpf_tables_share_the_same_full_width_table_renderer():
    assert "irTable(['Fonte Pagadora'" in HTML
    assert ",'','income')" in HTML
    assert ",'','monthly')" in HTML
    assert ",'','summary')" in HTML
    assert ",'','criteria')" in HTML


def test_irpf_header_row_is_one_continuous_full_width_band_after_global_mobile_rules():
    global_mobile = HTML.index(".tablewrap table.data {", HTML.index("/* Tabelas mantêm colunas"))
    final_style = HTML.index('<style id="irpf-full-width-table-headers">')
    head_row = HTML.index('<thead><tr class="ir-table-header-row">')
    assert final_style > global_mobile
    assert head_row > 0
    assert "background:var(--panel2)!important" in HTML[final_style:HTML.index("</style>", final_style)]
    final_css = HTML[final_style:HTML.index("</style>", final_style)]
    assert "#page-imposto table.ir-data>thead>tr.ir-table-header-row{" in final_css
    assert "display:table-row!important" in final_css
    assert "background:var(--panel2)!important" in final_css
    assert "background:transparent!important" in final_css
    assert "#page-imposto .ir-tablewrap>table.ir-data{" in final_css
    assert "display:table!important" in final_css


def test_irpf_mobile_specific_table_widths_override_global_max_content_rules():
    final_style = HTML.index('<style id="irpf-full-width-table-headers">')
    style = HTML[final_style:HTML.index("</style>", final_style)]
    assert "min-width:980px!important" in style
    assert "min-width:1000px!important" in style
    assert "width:100%!important" in style
    assert "table-layout:fixed!important" in style
