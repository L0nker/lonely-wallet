from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_patrimony_action_and_fii_cards_are_identifiable_and_use_larger_donuts():
    renderer_start = HTML.index("function renderPatrimonyDashboard(){")
    renderer_end = HTML.index("\nlet returnPageInitialized", renderer_start)
    renderer = HTML[renderer_start:renderer_end]
    styles_start = HTML.index('<style id="patrimony-action-fii-donut-expansion">')
    styles_end = HTML.index("</style>", styles_start)
    styles = HTML[styles_start:styles_end]

    assert 'data-class="${escapeHTML(key)}"' in renderer
    for asset_class in ("acao", "fii"):
        assert f'.patrimony-category-card[data-class="{asset_class}"] .patrimony-category-content' in styles
        assert f'.patrimony-category-card[data-class="{asset_class}"] .patrimony-category-chart' in styles

    assert "grid-template-columns: minmax(340px, 1.3fr) minmax(250px, .9fr)" in styles
    assert "max-width: none !important" in styles
    assert "height: clamp(330px, 32vw, 430px) !important" in styles


def test_patrimony_mobile_chart_layout_is_not_overridden_by_desktop_expansion():
    styles_start = HTML.index('<style id="patrimony-action-fii-donut-expansion">')
    styles_end = HTML.index("</style>", styles_start)
    styles = HTML[styles_start:styles_end]

    assert "@media (min-width: 761px)" in styles


def test_every_patrimony_doughnut_uses_the_same_expanded_size():
    styles_start = HTML.index('<style id="patrimony-action-fii-donut-expansion">')
    styles_end = HTML.index("</style>", styles_start)
    styles = HTML[styles_start:styles_end]

    assert "#patrimonyCategoryBreakdown .patrimony-category-card .patrimony-category-content" in styles
    assert "#patrimonyCategoryBreakdown .patrimony-category-card .patrimony-category-chart" in styles
    assert ".patrimony-overview {" in styles
    assert ".patrimony-overview-chart," in styles
    assert "height: clamp(330px, 32vw, 430px) !important" in styles
    assert "max-width: none !important" in styles


def test_all_patrimony_doughnuts_keep_one_shared_mobile_height():
    mobile_start = HTML.index('<style id="v6-1-48-mobile-proportional-layout">')
    mobile_end = HTML.index("</style>", mobile_start)
    mobile_styles = HTML[mobile_start:mobile_end]

    assert ".patrimony-overview-chart" in mobile_styles
    assert ".patrimony-category-chart" in mobile_styles
    assert "height: 230px !important" in mobile_styles
