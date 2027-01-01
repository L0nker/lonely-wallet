from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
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


def test_fixed_income_real_total_is_shown_in_global_tooltip_not_as_submetric():
    assert 'class="fixed-income-total-value-tooltip" data-app-tooltip=' in HTML
    assert 'Valor total com desconto\\n${brl(fixedIncomeDiscountSummary.total)}' in HTML
    assert 'fixedIncomeDiscountSubmetric' not in HTML
    assert 'fixed-income-discount-submetric' not in HTML
    assert 'Com descontos:' not in HTML


def test_fixed_income_tooltip_uses_default_cursor_and_theme_layer():
    assert '.fixed-income-total-value-tooltip' in HTML
    assert '[data-app-tooltip]:not(button):not(a)' in HTML
    assert 'cursor: default !important' in HTML


def test_release_metadata_is_7_0_26_and_synchronized():
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    status = json.loads((ROOT / "app/static/vendor/chartjs-build-status.json").read_text(encoding="utf-8"))
    assert version == CURRENT_VERSION
    assert f'version: "{CURRENT_VERSION}"' in compose
    assert compose.count(f"v={CURRENT_VERSION}") == 2
    assert status["application_version"] == version
