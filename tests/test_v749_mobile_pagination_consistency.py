from pathlib import Path


def test_all_paginations_have_the_same_mobile_control_pattern():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function mobilePaginationControlsMarkup(totalPages,currentPage,buildAction)' in source
    assert source.count('mobilePaginationControlsMarkup(totalPages,') == 6
    assert '.pagination-mobile-controls{display:none!important}' in source
    assert '.pagination-mobile-controls .pagination-page.active{border-color:var(--blue)!important' in source
    for selector in (
        '.summary-assets-pagination',
        '.operation-group-pagination',
        '.my-prov-pagination',
        '.opportunity-pagination',
        '.modal-pagination',
    ):
        assert selector in source


def test_mobile_pagination_uses_compact_first_current_and_last_pages():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert '[1,current-1,current,current+1,total]' in source
    assert "Página '+current+' de '+total" in source
    assert 'pagination-prev' in source and 'pagination-next' in source