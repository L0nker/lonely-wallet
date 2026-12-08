from pathlib import Path


def test_proventos_monthly_history_is_paginated_in_ten_year_rows():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'id="provMonthlyHistoryPagination" class="my-prov-pagination"' in source
    assert 'const PROV_MONTHLY_HISTORY_PAGE_SIZE=10;' in source
    assert 'visibleYears=years.slice((provHistoryPage-1)*PROV_MONTHLY_HISTORY_PAGE_SIZE,provHistoryPage*PROV_MONTHLY_HISTORY_PAGE_SIZE)' in source
    assert 'visibleYears.map(year=>' in source
    assert "myProvPaginationMarkup(historyPages,provHistoryPage,page=>'setProvHistoryPage('+page+')')" in source
    assert 'provHistoryPage=1' in source


def test_launch_monthly_consolidation_is_paginated_in_twelve_rows():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'id="launchConsolidationPagination" class="my-prov-pagination"' in source
    assert 'const LAUNCH_CONSOLIDATION_PAGE_SIZE=12;' in source
    assert 'visibleKeys=orderedKeys.slice((launchConsolidationPage-1)*LAUNCH_CONSOLIDATION_PAGE_SIZE,launchConsolidationPage*LAUNCH_CONSOLIDATION_PAGE_SIZE)' in source
    assert 'visibleKeys.map(k=>' in source
    assert "myProvPaginationMarkup(totalPages,launchConsolidationPage,page=>'setLaunchConsolidationPage('+page+')')" in source
    for field in ('launchGranularity','launchPeriod','launchType'):
        assert f'id="{field}" onchange="launchConsolidationPage=1;renderLaunchConsolidation()"' in source


def test_new_monthly_card_pagers_are_identical_to_my_proventos():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function myProvPaginationMarkup(totalPages,currentPage,actionForPage)' in source
    assert source.count('myProvPaginationMarkup(') == 4  # helper + Meus proventos + two cards
    assert 'else if(currentPage<=4)pages=[1,2,3,4,5,\'…\',totalPages]' in source
    assert 'else if(currentPage>=totalPages-3)pages=[1,\'…\',totalPages-4,totalPages-3,totalPages-2,totalPages-1,totalPages]' in source
    assert "'<span class=\"page-ellipsis\">…</span>'" in source
    assert 'Página ${currentPage} de ${totalPages}' in source
    assert "if(totalPages<=1)return '';" in source
    assert 'alwaysShow' not in source


def test_operation_group_pagination_remains_available():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function operationGroupPagination(key,totalPages,currentPage)' in source
    assert "return standardTablePagination('operation-group-pagination'" in source