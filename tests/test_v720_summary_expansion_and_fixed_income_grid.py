from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_summary_group_expansion_is_restored_and_persisted_in_local_storage():
    assert "SUMMARY_EXPANSION_STORAGE_KEY='lonelyWalletSummaryExpandedAssetGroupsV1'" in HTML
    assert "localStorage.getItem(SUMMARY_EXPANSION_STORAGE_KEY)" in HTML
    assert "localStorage.setItem(SUMMARY_EXPANSION_STORAGE_KEY,JSON.stringify(summaryExpandedAssetGroups))" in HTML
    toggle = HTML[HTML.index("function toggleSummaryAssetGroup(type){"):HTML.index("function getPositionCategoryOrder()", HTML.index("function toggleSummaryAssetGroup(type){"))]
    assert "persistSummaryExpandedAssetGroups();" in toggle


def test_positions_page_group_expansion_is_restored_and_persisted_in_local_storage():
    assert "POSITION_EXPANSION_STORAGE_KEY='lonelyWalletPositionExpandedAssetGroupsV1'" in HTML
    assert "localStorage.getItem(POSITION_EXPANSION_STORAGE_KEY)" in HTML
    assert "localStorage.setItem(POSITION_EXPANSION_STORAGE_KEY,JSON.stringify(expandedAssetGroups))" in HTML
    toggle = HTML[HTML.index("function toggleAssetGroup(type){"):HTML.index("function toggleSummaryAssetGroup(type){", HTML.index("function toggleAssetGroup(type){"))]
    assert "persistPositionAssetGroups();" in toggle


def test_summary_category_header_uses_one_shared_grid_for_all_classes():
    block = HTML.split('<style id="v7-0-21-summary-category-alignment">', 1)[1].split("</style>", 1)[0]
    assert ".summary-position-groups .summary-category-toggle," in block
    assert "grid-template-columns:minmax(150px,1.25fr) repeat(5,minmax(76px,.7fr)) 26px" in block
    assert "fixed-income-category-head" not in block


def test_summary_insights_exclude_fixed_income_but_keep_diagnostics_for_other_classes():
    start = HTML.index("function renderPositionInsights(rows){")
    end = HTML.index("\nfunction toggleAssetGroup(", start)
    block = HTML[start:end]
    assert "const eligibleRows=allRows.filter(isVariableAssetForInsights)" in block
    assert "const countableRows=eligibleRows.filter" in block
    assert "diagnosticMarkup" in block


def test_portfolio_gain_only_counts_verified_valuation():
    start = HTML.index("function sumAssetCapitalGain(items){")
    end = HTML.index("\nfunction getAllTypesPortfolioHistory(", start)
    block = HTML[start:end]
    assert "if(!isPositionValuationVerified(item))return sum;" in block
