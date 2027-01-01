from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CURRENT_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")


def test_summary_category_variation_uses_same_green_red_pills_as_profitability():
    assert "const categoryVariationMarkup=categoryVariationAvailable" in HTML
    assert 'class="variation-pill ${categoryVariation>=0?\'positive\':\'negative\'} variation-money-trigger"' in HTML
    assert "categoryVariation>=0?'▲':'▼'" in HTML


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


def test_category_variation_cash_hint_matches_individual_asset_tooltips():
    assert "function categoryVariationSummary(items){" in HTML
    assert "Number(item.investido)*Number(item.variacao_pct)/100" in HTML
    assert "Quanto uma variação de ${pct(percentage)} representa?" in HTML
    assert "categoryVariationMoneyHint(allCategoryItems,categoryVariationSummaryData,categoryVariation)" in HTML
    assert "Ativos avaliados:" not in HTML[HTML.index('function categoryVariationMoneyHint('):HTML.index('function profitabilityMoneyHint(')]
    assert "return `Quanto uma variação de ${pct(percentage)} representa?\\n${brl(result.amount)}`;" in HTML


def test_category_profitability_tooltip_shows_only_prompt_and_amount():
    assert "function categoryProfitabilitySummary(items){" in HTML
    assert "Number(item.investido)*Number(item.lucro_pct)/100" in HTML
    assert "Quanto uma rentabilidade de ${pct(percentage)} representa?" in HTML
    profitability_helper = HTML[HTML.index('function categoryProfitabilityMoneyHint('):HTML.index('window.hideVariationMoneyTooltip')]
    assert "return `Quanto uma rentabilidade de ${pct(percentage)} representa?\\n${brl(result.amount)}`;" in profitability_helper
    assert "Inclui variação e proventos recebidos." not in profitability_helper
    assert "Ativos avaliados:" not in profitability_helper
    assert "class=\"variation-pill ${profitability>=0?'positive':'negative'} profitability-money-trigger\"" in HTML
    assert 'categoryProfitabilityMoneyHint(' in HTML
    assert 'onmouseenter="showVariationMoneyTooltip(event,this)"' in HTML


def test_mobile_category_variation_pill_keeps_the_green_red_badge_size():
    assert "#summaryGroups .summary-category-toggle > .metric-variation b .variation-pill" in HTML
    assert ".variation-pill.positive{background:rgba(0,190,145,.17);color:#00d4a0}" in HTML
    assert ".variation-pill.negative{background:rgba(232,91,121,.18);color:#ff7894}" in HTML


def test_mobile_patrimony_legend_fix_uses_the_v7037_inline_bar_layout():
    assert '<style id="v7-0-37-mobile-patrimony-overview-inline-bars">' in HTML
    assert "#allocationList .patrimony-class-row > .bar" in HTML
    css = HTML[HTML.index('<style id="v7-0-37-mobile-patrimony-overview-inline-bars">'):HTML.index("</style>", HTML.index('<style id="v7-0-37-mobile-patrimony-overview-inline-bars">'))]
    assert "grid-column: 1 / -1 !important" in css
    assert "grid-row: 2 !important" in css
    assert "grid-template-rows: auto auto !important" in css


def test_release_version_remains_729():
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == CURRENT_VERSION
