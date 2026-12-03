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


def test_fixed_income_summary_uses_same_grid_tracks_as_other_summary_classes():
    block = HTML.split('<style id="v7-0-20-fixed-income-shared-grid">', 1)[1].split("</style>", 1)[0]
    assert "grid-template-columns:minmax(150px,1.25fr) repeat(5,minmax(76px,.7fr)) 26px!important" in block
    assert "grid-template-columns:minmax(110px,1.1fr) repeat(3,minmax(0,.7fr)) 22px!important" in block


def test_fixed_income_positions_page_matches_peer_header_tracks_at_desktop():
    block = HTML.split('<style id="v7-0-20-fixed-income-shared-grid">', 1)[1].split("</style>", 1)[0]
    assert "grid-template-columns:minmax(210px,1.35fr) repeat(5,minmax(100px,.7fr)) 34px!important" in block
    assert "grid-template-columns:minmax(220px,1.75fr) repeat(5,minmax(105px,.85fr)) 26px!important" in block


def test_summary_insights_include_all_classes_and_report_unverified_positions():
    start = HTML.index("function renderPositionInsights(rows){")
    end = HTML.index("\nfunction toggleAssetGroup(", start)
    block = HTML[start:end]
    assert "const allRows=Array.isArray(rows)?rows:[]" in block
    assert "const countableRows=allRows.filter" in block
    assert "${Math.max(0,allRows.length-countableRows.length)} incompletos" in block
    assert "diagnosticMarkup" in block


def test_portfolio_gain_only_counts_verified_valuation():
    start = HTML.index("function sumAssetCapitalGain(items){")
    end = HTML.index("\nfunction getAllTypesPortfolioHistory(", start)
    block = HTML[start:end]
    assert "if(!isPositionValuationVerified(item))return sum;" in block
