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
