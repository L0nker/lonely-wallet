from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_summary_groups_include_every_configured_distribution_class_even_without_holdings():
    start = HTML.index("function renderPositionGroups(rows,hostId='summaryGroups',summaryMode=true){")
    end = HTML.index("\n// Os controles ficam em uma coluna própria", start)
    block = HTML[start:end]
    assert "const configuredCategoryKeys=summaryMode" in block
    assert "new Set((distributionItems||[]).map(item=>categoryKeyFromName(item?.nome)).filter(Boolean))" in block
    assert "configuredCategoryKeys.has(cat.key)" in block
    assert "(!rows.length&&(!summaryMode||!visibleCategories.length))" in block
    assert "Nenhum ativo cadastrado nesta categoria." in block


def test_distribution_maps_etfs_international_before_generic_etf():
    start = HTML.index("function categoryKeyFromName(name){")
    end = HTML.index("\nfunction positionCategoryKey", start)
    block = HTML[start:end]
    assert block.index("n.includes('etfs internacionais')") < block.index("if(n==='etfs'||n==='etf'||n.startsWith('etf '))")
    assert "return 'internacional'" in block
    assert "return 'etf'" in block


def test_fixed_income_is_excluded_from_profit_positions_and_highlights():
    helper = HTML[HTML.index("function isVariableAssetForInsights(item){"):HTML.index("\nfunction isPositionValuationVerified", HTML.index("function isVariableAssetForInsights(item){"))]
    assert "positionCategoryKey(item)!=='renda_fixa'" in helper
    insights = HTML[HTML.index("function renderPositionInsights(rows){"):HTML.index("\nfunction toggleAssetGroup(", HTML.index("function renderPositionInsights(rows){"))]
    assert "const eligibleRows=allRows.filter(isVariableAssetForInsights)" in insights
    assert "const countableRows=eligibleRows.filter" in insights
    assert "const sorted=eligibleRows.filter" in insights
    profit = HTML[HTML.index("function getProfitPositionRows(){"):HTML.index("\nfunction renderProfitPositionsModal", HTML.index("function getProfitPositionRows(){"))]
    assert "filter(item=>isVariableAssetForInsights(item)&&isVariableQuotedPosition(item))" in profit


def test_profit_card_hides_evaluated_percentage_and_diagnostic_counter_line():
    insights = HTML[HTML.index("function renderPositionInsights(rows){"):HTML.index("\nfunction toggleAssetGroup(", HTML.index("function renderPositionInsights(rows){"))]
    card = insights[insights.index('<div class="insight-title">Posições da carteira'):insights.index('<div class="insight-title">Oportunidades de compra')]
    assert "${winners} de ${eligibleRows.length}" in card
    assert "% avaliado" not in card
    assert "sem variação" in card
    assert 'class="blue" onclick="openProfitPositionsModal(\'neutro\')"' not in card
    assert 'openProfitPositionsModal(\'lucro\')' in card
    assert 'openProfitPositionsModal(\'prejuizo\')' in card
    assert "incompletos" not in card


def test_all_category_headers_use_same_columns_and_fixed_income_total_tooltip():
    start = HTML.index("const categoryTitleMarkup=`<span class=\"asset-category-title\"")
    end = HTML.index("const moveControls=", start)
    header = HTML[start:end]
    assert "const categoryMetrics=`${categoryTitleMarkup}" in header
    assert "totalValueMarkup" in header
    assert "fixed-income-total-value-tooltip" in header
    assert "fixed-income-leading-group" not in header
    assert "fixedIncomeHeadClass" not in header
    style = HTML.split('<style id="v7-0-21-summary-category-alignment">', 1)[1].split("</style>", 1)[0]
    assert ".summary-position-groups .summary-category-toggle," in style
    assert "repeat(5,minmax(76px,.7fr)) 26px" in style
    assert "fixedIncomeRealTooltip" in HTML
    assert "Com descontos:" not in HTML


def test_empty_configured_category_shows_zero_total_not_unverified_balance():
    assert "const totalValueLabel=!allCategoryItems.length||categoryValuedCount?brl(total):'Dados incompletos';" in HTML
