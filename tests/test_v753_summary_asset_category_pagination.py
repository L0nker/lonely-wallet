from pathlib import Path


def test_summary_asset_categories_paginate_independently_every_twenty_assets():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'const summaryCategoryPages={};' in source
    assert 'const SUMMARY_ASSETS_PAGE_SIZE=20;' in source
    assert 'categoryRows=actualRows.filter(item=>positionCategoryKey(item)===cat.key)' in source
    assert 'categoryPages=Math.max(1,Math.ceil(allCategoryItems.length/SUMMARY_ASSETS_PAGE_SIZE))' in source
    assert 'allCategoryItems.slice((categoryPage-1)*SUMMARY_ASSETS_PAGE_SIZE,categoryPage*SUMMARY_ASSETS_PAGE_SIZE)' in source
    assert 'summaryCategoryPages[cat.key]=categoryPage' in source
    assert 'function changeSummaryAssetsPage(category,page)' in source


def test_summary_category_pagination_is_rendered_only_when_card_is_expanded():
    source = Path('app/templates/index.html').read_text(encoding='utf-8')
    assert 'function summaryCategoryPagination(category,totalPages,currentPage,expanded)' in source
    assert "if(!expanded||totalPages<=1)return '';" in source
    assert "summaryCategoryPagination(cat.key,categoryPages,categoryPage,expanded)" in source
    assert '.asset-category.collapsed .asset-category-body{display:none}' in source
    assert '.summary-assets-pagination{width:100%;box-sizing:border-box;margin:0;padding:12px 10px;border-top:1px solid var(--line);background:var(--panel)}' in source