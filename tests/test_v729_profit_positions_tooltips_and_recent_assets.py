from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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
    assert "const recentQuantityLabel=asset=>" in block
    assert "asset?.purchasedQuantity" in block
    assert "const recentPurchaseValueLabel=asset=>" in block
    assert "asset?.purchasedValue" in block
    assert 'class="insight-recent-quantity">Qtd. comprada ${recentQuantityLabel(asset)}' in block
    assert 'class="insight-recent-value">Valor do lançamento ${recentPurchaseValueLabel(asset)}' in block
    assert "recentHoldingFor" not in block
    assert block.index('class="insight-recent-quantity"') < block.index('class="insight-recent-value"') < block.index('<time>')
    assert '</div><span class="insight-recent-quantity">' in block


def test_recent_asset_quantity_value_and_date_share_one_horizontal_row():
    assert 'id="v7-0-29-recent-assets-meta-layout-fix"' in HTML
    style = HTML[HTML.index('<style id="v7-0-29-recent-assets-meta-layout-fix">'):HTML.index('</style>', HTML.index('<style id="v7-0-29-recent-assets-meta-layout-fix">'))]
    assert 'grid-template-columns:minmax(88px,1fr) 72px 126px 62px!important;' in style
    assert 'grid-template-columns:minmax(72px,1fr) 66px 116px 58px!important;' in style
    assert '.insight-recent-row>.insight-recent-quantity' in style
    assert '.insight-recent-row>.insight-recent-value' in style
    assert '.insight-recent-row>time' in style
    assert 'align-items:start!important;' in style
    assert 'grid-template-columns:minmax(58px,1fr) 58px 98px 50px!important;' in style
    assert style.count('grid-template-columns:minmax(') >= 3
    assert 'align-self:start!important;' in style
    assert 'padding-top:6px!important;' in style
    assert 'column-gap:6px!important;' in style
    assert 'column-gap:5px!important;' in style
    assert 'column-gap:3px!important}' in style
    assert 'white-space:nowrap!important;' in style
    assert '@media(max-width:700px)' in style
    assert '@media(max-width:380px)' in style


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
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == "7.0.29"


def test_opportunity_portfolio_cell_uses_the_green_ideal_balance_apport_tooltip():
    helper_start = HTML.index("function idealBalanceTooltipMarkup(")
    helper_end = HTML.index("\nfunction hideIdealBalanceTooltip", helper_start)
    helper = HTML[helper_start:helper_end]
    assert "idealBalanceHint(assetValue,share,numericIdeal,totalPortfolio)" in helper
    assert "Quanto preciso aportar para atingir o balanceamento ideal?" in HTML
    assert 'class=\"ideal-balance-hint\"' in helper
    assert 'showIdealBalanceTooltip(event,this)' in helper
    assert 'moveIdealBalanceTooltip(event,this)' in helper
    assert 'data-action=\"${action}\"' in helper
    assert "action==='buy'?'is-buy'" in HTML
    assert "const hasMetrics=assetValue!==null" in helper
    assert "!hasIdeal||!hasMetrics?'neutral'" in helper
    assert '.ideal-balance-floating-tooltip.is-buy{border-color:#12c98b;color:#12c98b}' in HTML

    asset_cell = HTML[HTML.index("['idealPct','% Ideal'"):HTML.index("['comprar','Comprar?'")]
    assert "idealBalanceTooltipMarkup(current,share,ideal,totalPortfolio,label)" in asset_cell

    opportunity_start = HTML.index("function renderOpportunityModal(){")
    opportunity_end = HTML.index("\nfunction changeOpportunityPage", opportunity_start)
    opportunity = HTML[opportunity_start:opportunity_end]
    assert "idealBalanceTooltipMarkup(verifiedPositionCurrentValue(item),item.portfolioPct,item.idealPct,item.portfolioTotal" in opportunity


def test_opportunity_portfolio_percentage_uses_the_same_verified_total_as_asset_rows():
    start = HTML.index("function getOpportunityRows(){")
    end = HTML.index("\nlet opportunityPage", start)
    block = HTML[start:end]
    assert "all.reduce((sum,item)=>sum+(verifiedPositionCurrentValue(item)||0),0)" in block
    assert "portfolioTotal:totalPortfolio" in block
    assert "currentValue/totalPortfolio*100" in block
