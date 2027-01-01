from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(start_text, next_text):
    start = HTML.index(start_text)
    end = HTML.index(next_text, start + len(start_text))
    return HTML[start:end]


def test_shared_asset_icon_helper_uses_same_logo_source_and_fallback_as_portfolio():
    helper = block_after("function assetLogoMarkup(", "// Fallback seguro para logos")
    assert "https://icons.brapi.dev/icons/" in helper
    assert "asset-logo-fallback" in helper
    assert "asset-fixed-logo" in helper
    assert "holding?.logo" in helper


def test_summary_insight_cards_render_asset_icons():
    insights = block_after("function renderPositionInsights(rows){", "\nfunction toggleAssetGroup(")
    assert "assetLogoMarkup(asset.ticker,asset.tipo)" in insights
    assert "assetLogoMarkup(item.ticker,item.tipo)" in insights
    assert "asset-inline-label" in insights


def test_portfolio_highlights_show_two_best_and_two_worst_with_icons():
    insights = block_after("function renderPositionInsights(rows){", "\nfunction toggleAssetGroup(")
    assert "const bestPositions=sorted.slice(0,bestCount);" in insights
    assert "const bestCount=Math.min(2,sorted.length);" in insights
    assert "const worstPositions=sorted.slice().reverse().filter(item=>!selectedBest.has(item)).slice(0,2);" in insights
    assert "Melhores posições" in insights
    assert "Piores posições" in insights
    assert "assetLogoMarkup(item.ticker,item.tipo)" in insights
    assert "mesmo percentual da coluna Rentabilidade em Meus ativos" in insights
    assert "const hasVerifiedValuation=item=>" in insights
    assert "!hasVerifiedValuation(item)" in insights


def test_portfolio_highlights_use_the_same_accumulated_return_as_asset_table():
    insights = block_after("function renderPositionInsights(rows){", "\nfunction toggleAssetGroup(")
    assert "const totalReturnPct=item=>profitPositionReturnPct(item);" in insights
    assert "totalReturnPct(item)!==null" in insights
    assert ".sort((a,b)=>totalReturnPct(b)-totalReturnPct(a));" in insights
    assert "const value=totalReturnPct(item),positive=value>=0;" in insights
    assert "const title=profitabilityMoneyHint(item,value);" in insights
    assert "appreciationPct" not in insights
    assert "pluggy_variacao_pct" not in insights
    assert "Variação do capital investido" not in insights
    assert "mesmo percentual da coluna Rentabilidade em Meus ativos" in insights


def test_fixed_income_operations_asset_column_is_left_aligned_like_other_asset_groups():
    assert 'class="data operation-records-table"' in HTML
    assert '.operation-group .operation-records-table th:nth-child(2)' in HTML
    assert '.operation-group .operation-records-table td:nth-child(2) > .asset-inline-label' in HTML
    assert 'text-align: left !important' in HTML
    assert 'margin: 0 !important; justify-content: flex-start !important' in HTML


def test_proventos_distribution_modal_legend_includes_asset_logos_and_mobile_scroll():
    assert "type:assetTypes[name]||'outros'" in HTML
    assert "assetLogoMarkup(item.name,item.type||'outros')" in HTML
    assert '#provDistributionBack .prov-distribution-content' in HTML
    assert 'overflow-y: auto !important' in HTML
    assert '#provDistributionBack .prov-distribution-list' in HTML


def test_opportunities_modal_rows_include_asset_icons():
    modal = block_after("function renderOpportunityModal(){", "\nfunction changeOpportunityPage")
    assert "assetLogoMarkup(item.ticker,item.tipo)" in modal
    assert "class=\"asset-inline-label\"" in modal


def test_my_proventos_rows_include_asset_icons():
    proventos = block_after("const myRows=filterMyProvents(rows,eventType);", "\n if(pagination)pagination.innerHTML=myProvPaginationMarkup")
    assert "assetLogoMarkup(ticker,assetType)" in proventos
    assert "class=\"asset-inline-label\"" in proventos


def test_operations_by_asset_rows_include_asset_icons():
    ops = block_after("function renderOperationsByType(allOps){", "\nfunction renderImportedBalances")
    assert "assetLogoMarkup(o.ticker,o.tipo)" in ops
    assert "class=\"asset-inline-label\"" in ops


def test_theme_and_privacy_controls_have_no_native_tooltips():
    assert 'id="privacyToggle" type="button" aria-label="Ocultar valores" title=' not in HTML
    assert 'id="themeToggle" type="button" aria-label="Ativar tema claro" title=' not in HTML
    theme = block_after("function applyTheme(light){", "\nfunction toggleTheme")
    privacy = block_after("function applyPrivacy(hidden){", "\nfunction togglePrivacy")
    assert "b.removeAttribute('title')" in theme
    assert "b.removeAttribute('title')" in privacy
    assert "b.title=" not in theme
    assert "b.title=" not in privacy


def test_compact_asset_icons_preserve_responsive_dimensions():
    assert ".asset-logo-wrap.asset-logo-compact" in HTML
    assert ".asset-logo.asset-logo-compact" in HTML
    assert ".asset-fixed-logo.asset-logo-compact" in HTML
    assert ".asset-inline-label" in HTML


def test_release_metadata_is_v702():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    chart_status = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    assert chart_status["application_version"] == version


def test_mobile_my_assets_rows_reflow_to_two_column_cards_with_field_labels():
    assert 'id="v7-0-1-mobile-asset-data-cards"' in HTML
    assert 'renderCell(i).replace' in HTML
    assert 'data-label="${escapeHTML(label)}"' in HTML
    assert 'td[data-col="ticker"]::before' in HTML
    assert 'grid-template-columns: repeat(2, minmax(0, 1fr)) !important' in HTML
    assert 'content: attr(data-label)' in HTML
    assert '#summaryGroups .fixed-income-leading-group > .fixed-income-discount-total' in HTML

def test_mobile_my_assets_category_header_keeps_primary_metrics_visible():
    block = HTML.split('<style id="v7-0-1-mobile-asset-data-cards">', 1)[1].split('</style>', 1)[0]
    assert '.summary-category-toggle > .asset-category-metric' in block
    assert 'display: flex !important' in block
    assert '.summary-category-toggle > .asset-category-chevron' in block
    assert '.fixed-income-leading-group > .fixed-income-discount-total' in block
