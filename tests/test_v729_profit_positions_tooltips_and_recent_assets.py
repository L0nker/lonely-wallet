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


def test_recent_assets_card_shows_current_position_quantity_and_value():
    start = HTML.index("function renderPositionInsights(rows){")
    end = HTML.index("\nfunction toggleAssetGroup", start)
    block = HTML[start:end]

    assert "const recentHoldingFor=asset=>" in block
    assert "categoryKeyFromName(item?.tipo||item?.classe)===category" in block
    assert "const recentQuantityLabel=item=>" in block
    assert "const recentCurrentValueLabel=item=>" in block
    assert 'class="insight-recent-meta"' in block
    assert 'class="insight-recent-quantity">Qtd. ${recentQuantityLabel(holding)}' in block
    assert 'class="insight-recent-value">Valor ${recentCurrentValueLabel(holding)}' in block


def test_recent_asset_position_meta_is_displayed_to_the_right_of_asset_identity():
    assert 'id="v7-0-29-recent-assets-meta-layout-fix"' in HTML
    assert ".insight-asset-copy{\n  display:grid!important;\n  grid-template-columns:minmax(0,1fr) auto!important;" in HTML
    assert ".insight-asset-copy>.asset-inline-label{\n  grid-column:1!important;" in HTML
    assert ".insight-recent-meta{\n  grid-column:2!important;\n  grid-row:1 / span 2!important;\n  display:grid!important;" in HTML
    assert "justify-items:end!important;" in HTML
    assert "text-align:right!important;" in HTML
    assert "white-space:nowrap!important;" in HTML
    assert "height:auto!important;" in HTML
    assert "grid-template-columns:minmax(0,1fr) auto!important;" in HTML


def test_release_version_remains_729():
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == "7.0.29"


def test_portfolio_share_tooltip_is_shared_by_asset_rows_and_buy_opportunities():
    helper_start = HTML.index("function portfolioShareMoneyHint(")
    helper_end = HTML.index("\nfunction categoryProfitabilitySummary", helper_start)
    helper = HTML[helper_start:helper_end]
    assert "Quanto ${pct(share)} representa na carteira?" in helper
    assert "${brl(value)} de ${brl(total)}" in helper
    assert 'class="portfolio-share-money-trigger variation-money-trigger"' in helper
    assert 'showVariationMoneyTooltip(event,this)' in helper
    assert 'moveVariationMoneyTooltip(event,this)' in helper
    assert 'hideVariationMoneyTooltip()' in helper
    assert 'tabindex="0"' in helper

    asset_cell = HTML[HTML.index("['portfolioPct','% Carteira'"):HTML.index("['idealPct','% Ideal'")]
    assert "portfolioShareTooltipMarkup(i,share,totalPortfolio)" in asset_cell

    opportunity_start = HTML.index("function renderOpportunityModal(){")
    opportunity_end = HTML.index("\nfunction changeOpportunityPage", opportunity_start)
    opportunity = HTML[opportunity_start:opportunity_end]
    assert "portfolioShareTooltipMarkup(item,item.portfolioPct,item.portfolioTotal)" in opportunity


def test_opportunity_portfolio_percentage_uses_the_same_verified_total_as_asset_rows():
    start = HTML.index("function getOpportunityRows(){")
    end = HTML.index("\nlet opportunityPage", start)
    block = HTML[start:end]
    assert "all.reduce((sum,item)=>sum+(verifiedPositionCurrentValue(item)||0),0)" in block
    assert "portfolioTotal:totalPortfolio" in block
    assert "currentValue/totalPortfolio*100" in block
