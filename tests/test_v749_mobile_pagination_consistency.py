from pathlib import Path


def test_all_pagination_views_use_the_same_proventos_renderer():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function paginationControlsMarkup(totalPages,currentPage,buildAction)' in source
    assert source.count('paginationControlsMarkup(totalPages,') == 7  # declaration + six consumers
    assert 'pagination-desktop-controls' not in source
    assert 'pagination-mobile-controls' not in source
    assert 'class="pagination-controls"' in source
    assert "pages=[1,2,'…',total]" in source
    assert "Página '+current+' de '+total" in source
    assert 'Anterior' in source and 'Próximo' in source
    assert '.pagination-controls .pagination-page.active{background:var(--panel2);border-color:var(--blue)' in source


def test_pagination_renderer_is_used_by_all_paged_sections():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    for key in ('assetTransactionsPage', 'opportunityPage', 'profitPositionsPage', 'myProvPage'):
        assert f'paginationControlsMarkup(totalPages,{key},' in source
    assert source.count('paginationControlsMarkup(totalPages,currentPage,') == 3  # declaration + summary + operations