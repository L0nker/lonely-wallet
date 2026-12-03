from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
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


def test_mobile_summary_displays_fixed_income_discount_inside_total_metric():
    css = _mobile_fix_css()
    assert ".fixed-income-discount-submetric" in css
    assert "display: block !important" in css
    assert ".summary-category-toggle:has(.fixed-income-discount-submetric) > .metric-total" in css
    assert "grid-template-rows: 30px minmax(56px, auto) 43px !important" in css
    assert '<small class="fixed-income-discount-submetric">Com descontos:' in HTML


def test_mobile_fixed_income_discount_keeps_room_on_very_narrow_screens():
    css = _mobile_fix_css()
    assert "@media (max-width: 340px)" in css
    assert "grid-template-rows: 30px minmax(56px, auto) 43px 43px !important" in css


def test_release_metadata_is_7_0_25_and_compose_assets_are_synchronized():
    import json
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    status = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == "7.0.28"
    assert 'version: "7.0.28"' in compose
    assert compose.count("v=7.0.28") == 2
    assert status["application_version"] == version
