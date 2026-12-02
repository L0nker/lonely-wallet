from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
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


def test_portfolio_highlights_show_one_best_and_one_worst_with_icons():
    insights = block_after("function renderPositionInsights(rows){", "\nfunction toggleAssetGroup(")
    assert "const bestPositions=sorted.slice(0,1);" in insights
    assert "const worstPositions=sorted.length>1?sorted.slice(-1).reverse():[];" in insights
    assert "Melhor posição" in insights
    assert "Pior posição" in insights
    assert "assetLogoMarkup(item.ticker,item.tipo)" in insights


def test_opportunities_modal_rows_include_asset_icons():
    modal = block_after("function renderOpportunityModal(){", "\nfunction changeOpportunityPage")
    assert "assetLogoMarkup(item.ticker,item.tipo)" in modal
    assert "class=\"asset-inline-label\"" in modal


def test_my_proventos_rows_include_asset_icons():
    proventos = block_after("const myRows=filterMyProvents(rows,eventType);", "\n if(pagination){")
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


def test_release_metadata_is_v700():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    chart_status = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == "7.0.0"
    assert 'version: "7.0.0"' in compose
    assert compose.count("v=7.0.0") == 2
    assert chart_status["application_version"] == version
