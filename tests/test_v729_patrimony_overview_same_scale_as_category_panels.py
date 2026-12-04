from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
STYLE_ID = "v7-0-29-patrimony-overview-match-category-panels"


def test_overview_uses_same_column_ratio_as_per_class_panels():
    assert f'<style id="{STYLE_ID}">' in HTML
    css = HTML[HTML.index(f'<style id="{STYLE_ID}">'):HTML.index('</style>', HTML.index(f'<style id="{STYLE_ID}">'))]
    assert 'grid-template-columns: minmax(230px, .9fr) minmax(260px, 1.1fr) !important' in css
    assert 'gap: 24px !important' in css


def test_overview_doughnut_matches_per_class_chart_dimensions():
    css = HTML[HTML.index(f'<style id="{STYLE_ID}">'):HTML.index('</style>', HTML.index(f'<style id="{STYLE_ID}">'))]
    assert 'height: 245px !important' in css
    assert 'max-width: 360px !important' in css


def test_overview_legend_rows_use_same_name_value_bar_grid_as_asset_rows():
    css = HTML[HTML.index(f'<style id="{STYLE_ID}">'):HTML.index('</style>', HTML.index(f'<style id="{STYLE_ID}">'))]
    assert '#allocationList .patrimony-class-row' in css
    assert 'grid-template-columns: minmax(120px, 1fr) auto minmax(70px, 100px) !important' in css
    assert 'gap: 12px !important' in css
    assert 'padding: 8px 2px !important' in css
