from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_mobile_category_header_has_balanced_internal_spacing():
    assert 'id="v7-0-4-mobile-category-card-polish"' in HTML
    assert "padding: 14px !important" in HTML
    assert "top: 14px !important" in HTML
    assert "right: 14px !important" in HTML
    assert "gap: 13px 12px !important" in HTML


def test_mobile_category_metrics_follow_consistent_grid():
    block = HTML.split('<style id="v7-0-4-mobile-category-card-polish">', 1)[1].split("</style>", 1)[0]
    for selector in (
        "#summaryGroups .summary-category-toggle > .metric-assets",
        "#summaryGroups .summary-category-toggle > .metric-total",
        "#summaryGroups .summary-category-toggle > .metric-allocation",
        "#summaryGroups .summary-category-toggle > .metric-variation",
        "#summaryGroups .summary-category-toggle > .metric-profitability",
        "#summaryGroups .summary-category-toggle > .asset-category-chevron",
    ):
        assert selector in block
    assert "grid-template-columns: repeat(3, minmax(0, 1fr)) 22px !important" in block
    assert "grid-template-columns: repeat(2, minmax(0, 1fr)) 22px !important" in block


def test_fixed_income_discount_and_allocation_keep_distinct_cells():
    block = HTML.split('<style id="v7-0-4-mobile-category-card-polish">', 1)[1].split("</style>", 1)[0]
    assert "grid-column: 3 !important;\n    grid-row: 2 !important" in block
    assert ".summary-category-toggle.fixed-income-category-head > .metric-allocation" in block
    assert "grid-column: 3 !important; grid-row: 3 !important" in block


def test_desktop_and_expanded_table_rules_are_not_replaced():
    block = HTML.split('<style id="v7-0-4-mobile-category-card-polish">', 1)[1].split("</style>", 1)[0]
    assert "@media (max-width: 760px)" in block
    assert "#summaryGroups .asset-category .data.proportional-assets-table" not in block
