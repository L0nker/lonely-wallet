from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_fused_favorites_calculator_shortcut_uses_the_favorites_star_icon():
    header = HTML.split('<div class="topright" id="topActions">', 1)[1].split("</div></header>", 1)[0]
    button = header.split('id="favoritesShortcut"', 1)[1].split("</button>", 1)[0]
    assert 'aria-label="Abrir Favoritos e Calculadora"' in button
    assert "closeMobileHeaderMenu();showPage('favoritos')" in header
    assert "<svg" in button and "viewBox=\"0 0 24 24\"" in button
    assert "M12 3.5 14.62 8.8" in button
    assert "<rect" not in button
    assert "calculatorShortcut" not in HTML


def test_mobile_add_operation_button_spans_both_header_columns():
    styles = HTML[HTML.index('<style id="v7-0-29-summary-top-cards-balanced-spacing">'):HTML.index("</style>", HTML.index('<style id="v7-0-29-summary-top-cards-balanced-spacing">'))]
    assert "@media(max-width:760px)" in styles
    assert ".topright > .primary{grid-column:1 / -1!important" in styles


def test_real_patrimony_percentage_css_is_inside_a_stylesheet_and_document_is_well_formed():
    assert ".summary-investor10>.patrimony-stat-card .summary-patrimony-real-variation{" in HTML
    assert HTML.rstrip().endswith("</body></html>")
    assert HTML.index(".summary-investor10>.patrimony-stat-card .summary-patrimony-real-variation{") < HTML.rindex("</style>")
