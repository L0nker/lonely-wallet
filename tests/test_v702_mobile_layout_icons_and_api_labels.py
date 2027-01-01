from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def block_after(start_text, next_text):
    start = HTML.index(start_text)
    end = HTML.index(next_text, start + len(start_text))
    return HTML[start:end]


def test_mobile_category_header_uses_compact_three_row_grid():
    css = HTML.split('<style id="v7-0-2-mobile-assets-layout">', 1)[1].split('</style>', 1)[0]
    assert "#summaryGroups .summary-category-toggle>.metric-assets" in css
    assert "#summaryGroups .summary-category-toggle>.metric-total" in css
    assert "#summaryGroups .summary-category-toggle>.metric-variation" in css
    assert "#summaryGroups .summary-category-toggle>.metric-profitability" in css
    assert "#summaryGroups .summary-category-toggle>.metric-allocation" in css
    assert "display:contents!important" in css
    assert "flex-direction:row!important" in css


def test_mobile_asset_rows_keep_actions_in_ticker_header_and_use_two_or_three_columns():
    css = HTML.split('<style id="v7-0-2-mobile-assets-layout">', 1)[1].split('</style>', 1)[0]
    assert 'td[data-col="ticker"]' in css
    assert 'td[data-col="opcoes"]' in css
    assert 'grid-template-columns:repeat(2,minmax(0,1fr))!important' in css
    assert 'grid-template-columns:repeat(3,minmax(0,1fr))!important' in css
    assert 'td[data-col="opcoes"]::before{display:none!important' in css


def test_launch_distribution_legend_shows_asset_logo_or_type_icon():
    distribution = block_after("function renderLaunchDistribution(){", "\nfunction openLaunchDistribution(")
    assert "assetLogoMarkup(item.name,item.type)" in distribution
    assert "assetTypeIconMarkup(item.type)" in distribution
    assert 'class="launch-distribution-name"' in distribution
    assert "entries.map(x=>x.name)" in distribution


def test_proventos_type_distribution_uses_portuguese_category_labels_in_legend_and_chart():
    distribution = block_after("function setProvDistributionMode(mode){", "\nconst chartPalette=")
    assert "categoryKeyFromName(item.name)" in distribution
    assert "labels[typeKey]||item.name" in distribution
    assert "labels[categoryKeyFromName(x.name)||x.name]||x.name" in distribution


def test_api_provider_cards_render_actual_brand_logos_before_name():
    assert "function apiProviderIconMarkup(id)" in HTML
    cards = block_after("function renderAPIProviders(){", "\nasync function loadPluggyState(")
    assert 'class="api-provider-name"' in cards
    assert "apiProviderIconMarkup(p.id)" in cards
    assert "API_PROVIDER_BRAND_ASSETS" in HTML
    assert "api-provider-logo" in HTML
    assert "/static/api-providers/pluggy.png" in HTML
    assert "api-provider-icon" not in HTML


def test_release_v702_metadata_is_consistent():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    chart = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    assert chart["application_version"] == version


def test_readme_does_not_include_version_changelog_or_release_highlights():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Destaques da versão" not in readme
    assert "## Changelog" not in readme
    assert "Versão 7.0.3" not in readme



def test_pluggy_settings_keep_heading_but_remove_explanatory_legend():
    assert "Open Finance · Pluggy" in HTML
    assert "Integração bancária e de investimentos. Gerencie as credenciais e conexões independentemente das fontes de cotações." not in HTML


def test_api_settings_remove_security_and_scheduler_status_legends_but_keep_provider_statuses():
    assert '<div class="api-security-note"><b>Segurança:</b>' not in HTML
    assert "apiQuoteRotationSummary" not in HTML
    assert "Agendador automático de cotações indisponível." not in HTML
    assert "apiQuoteRotation.sources" in HTML
    assert "api-quote-rotation-status" in HTML


def test_readme_documents_api_credential_security_and_wallet_sharing_scope():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "armazenados criptografados no volume local" in readme
    assert "A página exige autenticação por usuário e PIN" in readme
    assert "compartilhadas entre as carteiras do mesmo usuário" in readme
    assert "`itemId`, contas e transações" in readme
    assert "não exponha a porta diretamente à internet" in readme
