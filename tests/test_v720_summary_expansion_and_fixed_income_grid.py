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


def test_summary_category_header_uses_table_columns_on_desktop_only():
    block = HTML.split('<style id="v7-0-37-summary-category-column-alignment">', 1)[1].split("</style>", 1)[0]
    renderer = HTML[HTML.index("function renderPositionGroups("):HTML.index("\nfunction alignCategoryMoveControls(", HTML.index("function renderPositionGroups("))]
    assert "@media (min-width: 761px)" in block
    assert "grid-template-columns:var(--summary-column-grid)!important" in block
    assert 'grid-column:var(--summary-col-assets)!important' in block
    assert 'grid-column:var(--summary-col-total)!important' in block
    assert 'grid-column:var(--summary-col-variation)!important' in block
    assert 'grid-column:var(--summary-col-profitability)!important' in block
    assert 'grid-column:var(--summary-col-allocation)!important' in block
    assert "min-width:1420px!important" in block
    assert "align-items:flex-end!important" in block
    assert 'const summaryColumnGridTemplate=widthKeys.map' in renderer
    assert 'data-summary-has-quantity=' in renderer
    assert 'const assetsMetricMarkup=`<span class="asset-category-metric metric-assets">' in renderer
    assert 'style="grid-column:' not in renderer
    assert 'if(hostId!==\'summaryGroups\'||window.innerWidth<761)return;' in HTML
    assert '.summary-desktop-asset-count{display:none!important}' in block

def test_price_update_tooltip_labels_the_quote_update_datetime():
    helper = HTML[HTML.index("function quoteUpdatedHint("):HTML.index("\n}", HTML.index("function quoteUpdatedHint("))]
    assert "Atualizado: data e horário indisponíveis" in helper
    assert "`Atualizado: ${dayOnly[3]}/${dayOnly[2]}/${dayOnly[1]}`" in helper
    assert "`Atualizado: ${dateText} às ${timeText}`" in helper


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
