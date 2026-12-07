from pathlib import Path


def test_proventos_monthly_history_is_paginated_in_ten_year_rows():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'id="provMonthlyHistoryPagination"' in source
    assert 'const PROV_MONTHLY_HISTORY_PAGE_SIZE=10;' in source
    assert 'visibleYears=years.slice((provHistoryPage-1)*PROV_MONTHLY_HISTORY_PAGE_SIZE,provHistoryPage*PROV_MONTHLY_HISTORY_PAGE_SIZE)' in source
    assert 'visibleYears.map(year=>' in source
    assert "standardTablePagination('operation-group-pagination','Paginação do histórico mensal'" in source
    assert 'provHistoryPage=1' in source


def test_launch_monthly_consolidation_is_paginated_in_twelve_rows():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'id="launchConsolidationPagination"' in source
    assert 'const LAUNCH_CONSOLIDATION_PAGE_SIZE=12;' in source
    assert 'visibleKeys=orderedKeys.slice((launchConsolidationPage-1)*LAUNCH_CONSOLIDATION_PAGE_SIZE,launchConsolidationPage*LAUNCH_CONSOLIDATION_PAGE_SIZE)' in source
    assert 'visibleKeys.map(k=>' in source
    assert "standardTablePagination('operation-group-pagination','Paginação da consolidação mensal'" in source
    for field in ('launchGranularity','launchPeriod','launchType'):
        assert f'id="{field}" onchange="launchConsolidationPage=1;renderLaunchConsolidation()"' in source


def test_existing_operations_and_new_cards_share_the_same_pagination_renderer():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function standardTablePagination(className,ariaLabel,totalPages,currentPage,actionForPage,alwaysShow=false)' in source
    assert "return standardTablePagination('operation-group-pagination'" in source
    assert source.count('standardTablePagination(') == 4
    assert 'id="provMonthlyHistoryPagination" class="operation-group-pagination"' in source
    assert 'id="launchConsolidationPagination" class="operation-group-pagination"' in source

def test_monthly_card_footers_remain_visible_when_only_one_page_exists():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function standardTablePagination(className,ariaLabel,totalPages,currentPage,actionForPage,alwaysShow=false)' in source
    assert "page=>'setProvHistoryPage('+page+')',true)" in source
    assert "page=>'setLaunchConsolidationPage('+page+')',true)" in source
    assert 'if(totalPages<=1&&!alwaysShow)return' in source