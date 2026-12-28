"""Tests for independent operation cards by asset class."""
from pathlib import Path

HTML = (Path(__file__).resolve().parents[1] / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_operation_groups_are_not_wrapped_in_a_single_parent_panel():
    expected = (
        '<div class="sectionhead launch-operation-groups-head"><div>'
        '<h2>Lançamentos por tipo de ativo</h2>'
        '<span class="mini">Cada classe de ativo é exibida em seu próprio card, com filtro e resumo independentes.</span>'
        '</div></div><div id="operationGroups" class="operation-groups"></div>'
    )
    assert expected in HTML
    assert (
        '<div class="panel section"><div class="panelhead"><h2>Lançamentos por tipo de ativo</h2>'
        '<span class="mini">Cada classe tem sua própria tabela e seu próprio filtro de ativos.</span>'
        '</div><div id="operationGroups" class="operation-groups"></div></div>'
    ) not in HTML


def test_each_asset_class_is_rendered_as_an_independent_full_width_card():
    start = HTML.index("function renderOperationsByType(allOps){")
    end = HTML.index("function renderImportedBalances(", start)
    renderer = HTML[start:end]

    assert 'operation-group" data-operation-group-key=' in renderer
    assert ".operation-groups{display:grid;gap:18px;margin:18px 0}" in HTML
    assert ".corporate-events-settings{margin:18px 0;padding:16px}" in HTML
    assert ".operation-group{display:block;width:100%;min-width:0;border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--panel)}" in HTML
    assert 'id="operationGroups" class="operation-groups"' in HTML


def test_operation_group_header_matches_the_standard_panel_header():
    start = HTML.index("function renderOperationsByType(allOps){")
    end = HTML.index("function renderImportedBalances(", start)
    renderer = HTML[start:end]

    assert 'class="operation-group-head panelhead"' in renderer
    assert '<h2 class="operation-group-title">' in renderer
    assert ".panelhead h2{font-size:15px;margin:0}" in HTML


def test_operation_group_tables_use_the_same_mobile_inset_as_their_header():
    marker = "/* No mobile, a tabela fica recuada no mesmo eixo do título, filtro e totais. */"
    start = HTML.index(marker)
    end = HTML.index("</style>", start)
    css = HTML[start:end]

    assert "#operationGroups .operation-group > .tablewrap" in css
    assert "width:calc(100% - 32px)!important" in css
    assert "margin:0 16px 16px!important" in css
    assert "overflow-x:auto!important" in css
    assert ".operation-group .data { min-width: 980px !important; }" in HTML


def test_operation_group_header_has_no_divider_above_the_table():
    start = HTML.index("#operationGroups .operation-group-head.panelhead{")
    rule = HTML[start:HTML.index("}", start)]

    assert "border:0!important" in rule
    assert "border-bottom" not in rule


def test_operation_actions_column_fits_both_buttons():
    assert ".operation-group .operation-records-table th:nth-child(8){width:250px!important}" in HTML
