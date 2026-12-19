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


def test_portfolio_gain_and_loss_breakdown_only_counts_verified_valuation():
    start = HTML.index("function sumAssetCapitalGainBreakdown(items){")
    end = HTML.index("\nfunction sumAssetCapitalGain(", start)
    block = HTML[start:end]
    assert "if(!isPositionValuationVerified(item))return totals;" in block
    assert "totals.gain+=variation" in block
    assert "totals.loss+=variation" in block


def test_asset_table_header_and_rows_share_one_column_group_for_all_categories():
    renderer = HTML[HTML.index("function renderPositionGroups("):HTML.index("\nfunction alignCategoryMoveControls(", HTML.index("function renderPositionGroups("))]
    assert "const widthKeys=[...shown.map(([key])=>key),'opcoes'];" in renderer
    assert "const proportionalCols=`<colgroup>${widthKeys.map" in renderer
    assert '<table class="data proportional-assets-table"' in renderer
    assert "${proportionalCols}<thead>" in renderer
    assert "${shown.map(([,label,renderCell])=>renderCell(i)" in renderer
    assert '<th data-col="opcoes">Opções</th>' in renderer


def test_desktop_asset_table_headers_and_rows_use_identical_cell_padding():
    block = HTML.split('<style id="v7-0-37-proportional-asset-table-alignment">', 1)[1].split("</style>", 1)[0]
    assert "@media (min-width: 761px)" in block
    assert ".asset-category .data.proportional-assets-table thead th," in block
    assert ".asset-category .data.proportional-assets-table tbody td {" in block
    assert "padding: 12px clamp(5px, .55vw, 10px) !important;" in block
    assert 'thead th[data-col="ticker"],' in block
    assert 'tbody td[data-col="ticker"] {' in block
    assert "padding: 12px 8px 12px 20px !important;" in block
    assert 'thead th[data-col="opcoes"],' in block
    assert 'tbody td[data-col="opcoes"] {' in block
    assert "padding: 12px 2px !important;" in block
    assert "justify-content: flex-start !important;" in block
    assert "text-align: left !important;" in block


def test_sort_indicator_is_absolute_and_does_not_shift_column_title():
    block = HTML.split('<style id="v7-0-37-proportional-asset-table-alignment">', 1)[1].split("</style>", 1)[0]
    indicator = block.split(".asset-category .data.proportional-assets-table .position-sort-indicator {", 1)[1].split("}", 1)[0]
    assert "position: absolute !important;" in indicator
    assert "top: 0 !important;" in indicator
    assert "right: 0 !important;" in indicator
    assert "bottom: 0 !important;" in indicator
    assert "display: grid !important;" in indicator