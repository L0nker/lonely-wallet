from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def _mobile_fix_css():
    start = HTML.index('<style id="v7-0-26-mobile-favorites-quote-shortcut-and-fixed-income-fit">')
    end = HTML.index("</style>", start)
    return HTML[start:end]


def test_mobile_favorites_calculator_is_between_identity_and_quote():
    css = _mobile_fix_css()
    assert "@media (max-width: 760px)" in css
    assert '"identity calculator quote"' in css
    assert ".favorite-calculator-button" in css
    assert "grid-column: 2 !important" in css
    assert "grid-row: 1 !important" in css
    assert ".favorite-asset-quote" in css
    assert ".favorite-metrics-grid" in css
    assert ".favorite-asset-actions" in css


def test_mobile_favorites_card_keeps_responsive_three_column_header():
    css = _mobile_fix_css()
    assert "grid-template-columns: minmax(0, 1fr) 34px minmax(78px, max-content) !important" in css
    assert "grid-template-columns: minmax(0, 1fr) 32px minmax(74px, max-content) !important" in css
    assert "grid-template-areas:" in css
    assert "width: 100% !important" in css
    assert "max-width: 100% !important" in css


def test_fixed_income_discount_has_room_and_is_not_clipped_on_mobile():
    css = _mobile_fix_css()
    assert "grid-template-rows: 30px minmax(68px, auto) 43px !important" in css
    assert "min-height: 68px !important" in css
    assert "max-height: none !important" in css
    assert "overflow: visible !important" in css
    assert "white-space: normal !important" in css
    assert "overflow-wrap: anywhere !important" in css
    assert '<small class="fixed-income-discount-submetric">Com descontos:' in HTML


def test_very_narrow_fixed_income_discount_has_expanded_second_row():
    css = _mobile_fix_css()
    assert "@media (max-width: 340px)" in css
    assert "grid-template-rows: 30px minmax(68px, auto) 43px 43px !important" in css


def test_release_metadata_is_7_0_26_and_synchronized():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    status = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == "7.0.28"
    assert 'version: "7.0.28"' in compose
    assert compose.count("v=7.0.28") == 2
    assert status["application_version"] == version
