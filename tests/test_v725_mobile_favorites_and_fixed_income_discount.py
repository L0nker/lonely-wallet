from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def _mobile_fix_css():
    start = HTML.index('<style id="v7-0-25-mobile-favorites-gutters-and-fixed-income-discount">')
    end = HTML.index("</style>", start)
    return HTML[start:end]


def test_mobile_favorites_asset_list_uses_one_bounded_column():
    css = _mobile_fix_css()
    assert "@media (max-width: 760px)" in css
    assert ".favorites-asset-list" in css
    assert "grid-template-columns: minmax(0, 1fr) !important" in css
    assert "width: 100% !important" in css
    assert ".favorite-asset-card:not(.favorite-result-card)" in css
    assert "margin-inline: 0 !important" in css


def test_mobile_favorites_outer_and_inner_cards_are_box_sized_and_bounded():
    css = _mobile_fix_css()
    assert ".favorites-asset-groups,\n  .favorites-class-group" in css
    assert "box-sizing: border-box !important" in css
    assert "max-width: 100% !important" in css
    assert "min-width: 0 !important" in css


def test_mobile_fixed_income_discount_is_available_from_total_value_tooltip():
    assert 'class="fixed-income-total-value-tooltip" data-app-tooltip=' in HTML
    assert 'Valor total com desconto' in HTML
    assert 'fixed-income-discount-submetric' not in HTML
    assert 'fixedIncomeDiscountSubmetric' not in HTML


def test_mobile_fixed_income_total_tooltip_uses_global_clamped_layer():
    assert 'max-height: calc(100vh - 24px);' in HTML
    assert 'overflow-y: auto;' in HTML
    assert 'fixed-income-total-value-tooltip' in HTML
    assert 'cursor: default !important' in HTML


def test_release_metadata_is_7_0_25_and_compose_assets_are_synchronized():
    import json
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    status = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    assert status["application_version"] == version
