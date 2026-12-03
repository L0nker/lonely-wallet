from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_summary_category_variation_uses_same_green_red_pills_as_profitability():
    assert "const categoryVariationMarkup=categoryVariationAvailable" in HTML
    assert 'class="variation-pill ${categoryVariation>=0?\'positive\':\'negative\'} variation-money-trigger"' in HTML
    assert "categoryVariation>=0?'▲':'▼'" in HTML
    assert "class=\"variation-pill ${profitability>=0?'positive':'negative'}\"" in HTML


def test_summary_category_variation_exposes_project_tooltip_for_mouse_and_keyboard():
    marker = 'class="variation-pill ${categoryVariation>=0?\'positive\':\'negative\'} variation-money-trigger"'
    start = HTML.index(marker)
    markup = HTML[start:HTML.index("</span>`", start)]
    for part in (
        'data-hint="${escapeHTML(categoryVariationHint)}"',
        'aria-label="${escapeHTML(categoryVariationHint.replace(/\\n/g,\' · \'))}"',
        'onmouseenter="showVariationMoneyTooltip(event,this)"',
        'onmousemove="moveVariationMoneyTooltip(event,this)"',
        'onmouseleave="hideVariationMoneyTooltip()"',
        'onfocus="showVariationMoneyTooltip(event,this)"',
        'onblur="hideVariationMoneyTooltip()"',
        'tabindex="0"',
    ):
        assert part in markup


def test_category_variation_cash_hint_sums_each_evaluated_asset_in_reais():
    start = HTML.index("function categoryVariationMoneyHint(items){")
    end = HTML.index("\n}\n", start) + 3
    helper = HTML[start:end]
    assert "item.investido" in helper
    assert "item.variacao_pct" in helper
    assert "Number(item.investido)*Number(item.variacao_pct)/100" in helper
    assert "Ativos avaliados:" in helper
    assert "brl(amount)" in helper


def test_mobile_category_variation_pill_keeps_the_green_red_badge_size():
    assert "#summaryGroups .summary-category-toggle > .metric-variation b .variation-pill" in HTML
    assert ".variation-pill.positive{background:rgba(0,190,145,.17);color:#00d4a0}" in HTML
    assert ".variation-pill.negative{background:rgba(232,91,121,.18);color:#ff7894}" in HTML


def test_mobile_patrimony_legend_fix_remains_in_the_v729_release():
    assert '<style id="v7-0-29-mobile-patrimony-overview-legend">' in HTML
    assert "#allocationList .patrimony-class-row > .bar" in HTML
    assert "grid-column: 1 / -1 !important" in HTML
    assert "grid-row: 2 !important" in HTML


def test_release_version_remains_729():
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == "7.0.29"
