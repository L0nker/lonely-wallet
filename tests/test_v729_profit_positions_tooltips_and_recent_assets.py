from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_profit_positions_modal_uses_the_same_variation_and_profitability_tooltips_as_asset_rows():
    start = HTML.index("function renderProfitPositionsModal(){")
    end = HTML.index("\nfunction openProfitPositionsModal", start)
    block = HTML[start:end]

    assert "const variationHint=variation===null?'':variationMoneyHint(item,variation);" in block
    assert "const profitabilityHint=profitabilityMoneyHint(item,profitability);" in block
    assert 'variation-money-trigger' in block
    assert 'profitability-money-trigger' in block
    for event in (
        'onmouseenter="showVariationMoneyTooltip(event,this)"',
        'onmousemove="moveVariationMoneyTooltip(event,this)"',
        'onmouseleave="hideVariationMoneyTooltip()"',
        'onfocus="showVariationMoneyTooltip(event,this)"',
        'onblur="hideVariationMoneyTooltip()"',
        'tabindex="0"',
    ):
        assert event in block


def test_recent_assets_card_shows_latest_purchase_quantity_and_transaction_value():
    start = HTML.index("function renderPositionInsights(rows){")
    end = HTML.index("\nfunction toggleAssetGroup", start)
    block = HTML[start:end]

    assert "const recentAssets=buildRecentPurchasedAssets(state.operacoes||[]).slice(0,2);" in block
    assert "const recentTooltipLabel=asset=>escapeHTML(recentPurchasedAssetTooltipText(asset)).replace(/\\n/g,'&#10;')" in block
    assert 'data-app-tooltip="${recentTooltipLabel(asset)}"' in block
    assert 'class="insight-recent-date-tooltip" tabindex="0"' in block
    assert "recentPurchasedAssetTooltipText(asset).replace(/\\n/g, '; ')" in block
    assert 'class="insight-recent-quantity"' not in block
    assert 'class="insight-recent-value"' not in block
    helper_start = HTML.index("function recentPurchasedAssetQuantityLabel(asset){")
    helper_end = HTML.index("\nfunction syncAssetTypeOptions", helper_start)
    helper = HTML[helper_start:helper_end]
    assert "asset?.purchasedQuantity" in helper and "asset?.purchasedValue" in helper
    assert "function recentPurchasedAssetTooltipText(asset)" in helper
    assert "Qtd. comprada:" in helper and "Valor do lançamento:" in helper
    assert "recentHoldingFor" not in block
    assert 'cursor:default!important;' in HTML[HTML.index('<style id="v7-0-29-recent-assets-date-tooltip">'):]


def test_recent_asset_details_move_to_the_themed_tooltip_on_launch_date():
    assert 'id="v7-0-29-recent-assets-date-tooltip"' in HTML
    style = HTML[HTML.index('<style id="v7-0-29-recent-assets-date-tooltip">'):HTML.index('</style>', HTML.index('<style id="v7-0-29-recent-assets-date-tooltip">'))]
    assert 'grid-template-columns:minmax(0,1fr) max-content!important;' in style
    assert '.insight-recent-date-tooltip' in style
    assert 'cursor:default!important;' in style
    assert 'text-align:right!important;' in style
    assert '@media(max-width:700px)' in style
    assert '@media(max-width:380px)' in style
    assert 'data-app-tooltip="${recentTooltipLabel(asset)}"' in HTML
    assert 'Qtd. comprada:' in HTML and 'Valor do lançamento:' in HTML


def test_recent_assets_quantity_is_aggregated_from_purchases_on_latest_purchase_day():
    helper_start = HTML.index("function buildRecentPurchasedAssets(operations){")
    helper_end = HTML.index("\nfunction syncAssetTypeOptions", helper_start)
    helper = HTML[helper_start:helper_end]

    assert "op?.lado||'compra'" in helper
    assert "side!=='compra'||status==='agendada'" in helper
    assert "purchasedQuantity:quantity,purchasedValue:purchaseValue" in helper
    assert "previous.purchasedQuantity+=quantity" in helper
    assert "previous.purchasedValue+=purchaseValue" in helper
    assert "quantity*Number(op?.preco||0)+Number(op?.custos||0)" in helper
    assert "date>previous.date" in helper
    assert 'data-tip="Mostra os dois ativos com compras mais recentes, a quantidade e o valor financeiro das compras realizadas na data da última compra."' in HTML


def test_release_version_remains_729():
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == CURRENT_VERSION


def test_summary_ideal_column_keeps_calculation_tooltip_with_default_style():
    asset_columns = HTML[HTML.index("['idealPct','% Ideal'"):HTML.index("['comprar','Comprar?'")]
    assert "idealBalanceTooltipMarkup(current,share,ideal,totalPortfolio,label)" in asset_columns
    assert "idealBalanceStatusMarkup" not in HTML
    assert "function idealBalanceTooltipMarkup(assetValue,share,ideal,totalPortfolio,label)" in HTML
    helper_start = HTML.index("function idealBalanceTooltipMarkup(")
    helper_end = HTML.index("\nfunction hideIdealBalanceTooltip", helper_start)
    helper = HTML[helper_start:helper_end]
    for event in (
        'onmouseenter="showIdealBalanceTooltip(event,this)"',
        'onmousemove="moveIdealBalanceTooltip(event,this)"',
        'onmouseleave="hideIdealBalanceTooltip()"',
        'onfocus="showIdealBalanceTooltip(event,this)"',
        'onblur="hideIdealBalanceTooltip()"',
        'tabindex="0"',
    ):
        assert event in helper
    assert ".ideal-balance-floating-tooltip.is-buy{border-color:var(--green,#20bd82)!important}" in HTML
    assert ".ideal-balance-floating-tooltip.is-sell{border-color:var(--red,#ef6680)!important}" in HTML
    style_start = HTML.index(".ideal-balance-floating-tooltip{")
    style_end = HTML.index("/* v2.0.30", style_start)
    tooltip_style = HTML[style_start:style_end]
    assert "background:var(--panel2,#20232c)!important;" in tooltip_style
    assert "color:var(--text,#f4f6fa)!important;" in tooltip_style
    assert "border-color:var(--green,#20bd82)!important" in tooltip_style
    assert "border-color:var(--red,#ef6680)!important" in tooltip_style
    assert 'title="Ordenar por ${escapeHTML(label)}"' in HTML
    assert "summaryMode?portfolioShareLabel(share):portfolioShareTooltipMarkup(i,share,totalPortfolio)" in HTML


def test_opportunity_table_shows_the_same_ideal_balance_tooltip_as_summary():
    assert '<th>% Carteira</th><th>% Ideal</th>' in HTML
    opportunity_start = HTML.index("function renderOpportunityModal(){")
    opportunity_end = HTML.index("function changeOpportunityPage", opportunity_start)
    opportunity = HTML[opportunity_start:opportunity_end]
    assert '<td>${portfolioShareLabel(item.portfolioPct)}</td>' in opportunity
    assert "idealBalanceTooltipMarkup(verifiedPositionCurrentValue(item),item.portfolioPct,item.idealPct,item.portfolioTotal,Number(item.idealPct).toLocaleString('pt-BR',{minimumFractionDigits:2,maximumFractionDigits:2})+'%')" in opportunity
    assert "idealBalanceStatusMarkup" not in opportunity

def test_opportunity_portfolio_percentage_uses_the_same_verified_total_as_asset_rows():
    start = HTML.index("function getOpportunityRows(){")
    end = HTML.index("\nlet opportunityPage", start)
    block = HTML[start:end]
    assert "all.reduce((sum,item)=>sum+(verifiedPositionCurrentValue(item)||0),0)" in block
    assert "portfolioTotal:totalPortfolio" in block
    assert "currentValue/totalPortfolio*100" in block
