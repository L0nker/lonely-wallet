from pathlib import Path

HTML = Path("app/templates/index.html").read_text(encoding="utf-8")


def block_after(start_marker, end_marker):
    start = HTML.index(start_marker)
    end = HTML.index(end_marker, start)
    return HTML[start:end]


def test_summary_assets_are_paginated_per_category_and_only_when_expanded():
    assert "const SUMMARY_ASSETS_PAGE_SIZE=20" in HTML
    renderer = block_after("function renderPositionGroups(", "\\nfunction idealBalanceHint(")
    assert "allCategoryItems.slice((categoryPage-1)*SUMMARY_ASSETS_PAGE_SIZE,categoryPage*SUMMARY_ASSETS_PAGE_SIZE)" in renderer
    assert "summaryMode&&expanded?summaryCategoryPagination(cat.key,categoryPages,categoryPage):''" in renderer
    handler = block_after("function changeSummaryAssetsPage(", "\\nfunction summaryCategoryPagination(")
    assert "scrollPaginatedCardIntoView('#summaryGroups .asset-category[data-category-key]','categoryKey',category)" in handler


def test_launch_groups_keep_fifteen_rows_per_page_and_scroll_to_selected_group():
    assert "const OPERATION_GROUP_PAGE_SIZE=15" in HTML
    renderer = block_after("function renderOperationsByType(allOps){", "\\nfunction renderImportedBalances(")
    assert "rows.slice((currentPage-1)*OPERATION_GROUP_PAGE_SIZE,currentPage*OPERATION_GROUP_PAGE_SIZE)" in renderer
    assert "operationGroupPagination(key,totalPages,currentPage)" in renderer
    assert 'data-operation-group-key="${escapeHTML(key)}"' in renderer
    handler = block_after("function setOperationGroupPage(", "\\nfunction operationGroupPagination(")
    assert "scrollPaginatedCardIntoView('#operationGroups .operation-group[data-operation-group-key]','operationGroupKey',key)" in handler


def test_desktop_pagination_scrolls_the_selected_card_into_view():
    assert "@media(min-width:651px)" in HTML
    assert "#summaryGroups .asset-category" in HTML
    assert "#operationGroups .operation-group{scroll-margin-top:88px}" in HTML
    assert "target.scrollIntoView({block:'start',behavior:reduceMotion?'auto':'smooth'})" in HTML
