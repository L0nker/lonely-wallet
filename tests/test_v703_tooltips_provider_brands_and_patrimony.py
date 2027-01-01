from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(start_text, next_text):
    start = HTML.index(start_text)
    end = HTML.index(next_text, start + len(start_text))
    return HTML[start:end]


def test_proventos_distribution_legend_uses_floating_tooltip_for_every_row():
    renderer = block_after("function setProvDistributionMode(mode){", "\n\nconst chartPalette=")
    assert "data-hint=\"${escapeHTML(tooltipText)}\"" in renderer
    assert "showVariationMoneyTooltip(event,this)" in renderer
    assert "moveVariationMoneyTooltip(event,this)" in renderer
    assert "onfocus=\"showVariationMoneyTooltip(event,this)\"" in renderer
    assert ".prov-distribution-item:hover:after{content:attr(data-tooltip)" not in HTML


def test_launch_distribution_legend_uses_the_same_floating_tooltip():
    renderer = block_after("function renderLaunchDistribution(){", "\nfunction openLaunchDistribution(")
    assert "const tooltipText=`${side==='venda'?'Venda':'Compra'}: ${brl(item.value)} · ${pct(share)}`" in renderer
    assert "data-hint=\"${escapeHTML(tooltipText)}\"" in renderer
    assert "showVariationMoneyTooltip(event,this)" in renderer


def test_launch_consolidation_chart_explains_net_amount_in_tooltip():
    renderer = block_after("function renderLaunchConsolidation(){", "\nfunction renderPatrimonyDashboard(")
    assert "afterBody:context=>" in renderer
    assert "Aportes líquidos:" in renderer


def test_patrimony_lists_include_asset_logos_and_category_marks():
    renderer = block_after("function renderPatrimonyDashboard(){", "\nlet returnPageInitialized=")
    assert "assetLogoMarkup(item.ticker,item.tipo)" in renderer
    assert "assetClassIconMarkup(key)" in renderer
    assert "patrimony-asset-name" in renderer
    assert "patrimony-category-title" in renderer


def test_provider_icons_use_only_active_api_provider_brands():
    assert "const API_PROVIDER_BRAND_ASSETS={" in HTML
    active = ["pluggy", "brapi", "hgbrasil", "bcb", "ibge", "yahoo", "coingecko", "dadosb3", "bolsai"]
    retired = ["fred", "tesouro", "cvm", "b3"]
    start = HTML.index("const API_PROVIDER_BRAND_ASSETS={")
    end = HTML.index("\n};", start)
    brand_assets = HTML[start:end]
    brand_keys = {line.strip().split(":", 1)[0] for line in brand_assets.splitlines()[1:] if ":" in line}
    for provider in active:
        assert provider in brand_keys
    for provider in retired:
        assert provider not in brand_keys
    assert "'/static/api-providers/pluggy.png'" in HTML
    assert 'class="api-provider-logo"' in HTML
    assert "api-provider-icon" not in HTML


def test_api_provider_logos_have_brand_fallback_when_remote_favicon_is_unavailable():
    assert "api-provider-wordmark" in HTML
    assert "image.hidden=true" in HTML
    assert "fallback.hidden=false" in HTML


def test_v703_release_metadata():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert version == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
