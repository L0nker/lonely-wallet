from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_fixed_income_reordering_buttons_remain_stacked_in_mobile_summary():
    block = HTML.split('id="v7-0-5-fixed-income-category-uniform-mobile"', 1)[1].split("</style>", 1)[0]
    assert "flex-direction: column !important" in block
    assert "top: 14px !important" in block
    assert "right: 14px !important" in block
    assert "left: auto !important" in block


def test_fixed_income_mobile_summary_uses_same_fixed_grid_tracks_as_other_categories():
    block = HTML.split('id="v7-0-5-fixed-income-category-uniform-mobile"', 1)[1].split("</style>", 1)[0]
    assert "grid-template-rows: 30px 43px 43px !important" in block
    assert "height: 43px !important" in block
    assert "max-height: 43px !important" in block
    assert "grid-template-rows: 30px 43px 43px 43px !important" in block


def test_profit_positions_detail_rows_include_shared_asset_logo_before_ticker():
    start = HTML.index("function renderProfitPositionsModal(){")
    end = HTML.index("\nfunction openProfitPositionsModal", start)
    block = HTML[start:end]
    assert "assetLogoMarkup(item.ticker,item.tipo,'compact',item.logo||'')" in block
    assert 'class="asset-inline-label"' in block
    assert '<td class="ticker">${tickerLabel}</td>' in block


def test_expanded_asset_tables_and_desktop_category_layout_remain_untouched():
    block = HTML.split('id="v7-0-5-fixed-income-category-uniform-mobile"', 1)[1].split("</style>", 1)[0]
    assert "@media (max-width: 760px)" in block
    assert "#summaryGroups .asset-category .data.proportional-assets-table" not in block
    assert "#profitPositionsRows .asset-inline-label" in block


def test_patrimony_class_icons_use_the_fixed_income_class_symbol_for_every_type():
    start = HTML.index("function assetClassIconMarkup(type){")
    end = HTML.index("\nfunction formatLaunchAssetType", start)
    block = HTML[start:end]
    assert "${escapeHTML(key)}" in block
    assert ">▤</span>`;" in block
    assert "assetLogoMarkup" not in block


def test_patrimony_uses_standard_class_icons_but_keeps_individual_asset_logos():
    start = HTML.index("function renderPatrimonyDashboard(){")
    end = HTML.index("\nlet returnPageInitialized", start)
    block = HTML[start:end]
    assert "${assetClassIconMarkup(key)}" in block
    assert "${assetLogoMarkup(item.ticker,item.tipo)}" in block
    assert "patrimony-asset-name" in block


def test_operations_by_asset_type_show_date_without_time():
    start = HTML.index("function renderOperationsByType(allOps){")
    end = HTML.index("\nfunction renderImportedBalances", start)
    block = HTML[start:end]
    assert "<th>Data</th><th>Ativo</th>" in block
    assert "const when=dateBR(o.data_execucao||o.data);" in block
    assert "toLocaleString('pt-BR')" not in block


def test_patrimony_class_icon_uses_the_same_dimensions_and_visual_tokens_as_fixed_income():
    block = HTML.split('<style id="v7-0-5-patrimony-class-icon-standard">', 1)[1].split("</style>", 1)[0]
    assert "width: 28px !important" in block
    assert "height: 28px !important" in block
    assert "background: #303745 !important" in block
    assert "color: #d7b16e !important" in block


def test_release_metadata_is_consistent_for_v705():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    status = (ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8")
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    assert f'"application_version": "{CURRENT_VERSION}"' in status
