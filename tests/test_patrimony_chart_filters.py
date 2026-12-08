from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")
MARKET = (ROOT / "app/market_overview.py").read_text(encoding="utf-8")
STOCK_DATA = (ROOT / "app/stock_data.py").read_text(encoding="utf-8")


def block_after(source, start_marker, end_marker):
    start = source.index(start_marker)
    end = source.index(end_marker, start + len(start_marker))
    return source[start:end]


def test_patrimony_reference_filters_are_available_on_all_requested_charts():
    assert 'id="patrimonyOverviewFilters"' in HTML
    renderer = block_after(HTML, "function patrimonyOverviewFilterMarkup()", "function patrimonyCategoryFilterMarkup(")
    for label in ("Tipo de ativos", "Ativos", "Exposição ao exterior", "Exibir posição ideal"):
        assert label in renderer

    filters = block_after(HTML, "function patrimonyCategoryFilterMarkup(", "function patrimonyOverviewLegendMarkup(")
    for label in ("Consolidado", "Por setor", "Por tipo", "Por segmento", "Exibir posição ideal"):
        assert label in filters
    assert "setPatrimonyCategoryView" in filters
    assert "setPatrimonyCategoryIdeal" in filters


def test_actions_and_fiis_charts_have_more_horizontal_space_and_height():
    styles = block_after(HTML, '<style id="v7-0-38-patrimony-large-donuts-and-filters">', "</style>")
    assert '.patrimony-category-card[data-class="acao"] .patrimony-category-chart' in styles
    assert '.patrimony-category-card[data-class="fii"] .patrimony-category-chart{height:410px' in styles
    assert "grid-template-columns:minmax(400px,1.25fr) minmax(300px,1fr)" in styles


def test_ideal_position_reuses_existing_sqlite_snapshot_logic():
    assert "function idealPercentForAsset(item)" in HTML
    helper = block_after(HTML, "function patrimonyIdealValue(item)", "function patrimonyOverviewGroups(")
    assert "idealPercentForAsset(item)" in helper
    assert "summary_ideal_pct_cache" in HTML
    renderer = block_after(HTML, "function renderPatrimonyDashboard(){", "let returnPageInitialized=false;")
    assert "patrimonyDoughnut('patrimonyIdealChart',idealRows,'ideal')" in renderer
    assert "patrimonyDoughnut(canvasId+'_ideal',idealRows,'ideal')" in renderer


def test_classification_fallback_uses_investidor10_only_for_missing_fields():
    assert "def _favorite_investidor10_classifications(tipo, ticker)" in MAIN
    endpoint = block_after(MAIN, "@app.route('/api/patrimonio/classificacoes'", "@app.route('/api/favoritos'")
    assert "_variable_quote_list('acao', '', 2000)" in endpoint
    assert "_variable_fii_list(ticker, 5, 'totalInvestors')" in endpoint
    assert "_favorite_investidor10_classifications('acao', ticker)" in endpoint
    assert "_favorite_investidor10_classifications('fii', ticker)" in endpoint
    assert "if not classification['setor'] or not classification['segmento']" in endpoint
    assert "if not classification['segmento'] or not classification['tipo_fii']" in endpoint
    assert "cache_ttl=30 * 86400, stale_ttl=90 * 86400" in MAIN
    assert "parse_investidor10_asset_classifications" in MAIN
    assert "def parse_investidor10_asset_classifications(html, tipo)" in MARKET


def test_fii_normalizer_preserves_the_fund_type_when_brapi_returns_it():
    assert "'tipo_fii': str(row.get('fundType')" in STOCK_DATA


def test_existing_patrimony_logo_and_chart_factory_paths_remain_covered():
    renderer = block_after(HTML, "function renderPatrimonyDashboard(){", "let returnPageInitialized=false;")
    assert "assetLogoMarkup(item.ticker,item.tipo)" in renderer
    assert "assetClassIconMarkup(key)" in renderer
    assert "chart('patrimonyChart','doughnut'" in renderer
    assert "chart(canvasId,'doughnut'" in HTML


def test_all_patrimony_doughnuts_use_the_actions_and_fiis_size():
    styles = block_after(HTML, '<style id="v7-0-38-patrimony-large-donuts-and-filters">', "</style>")
    assert ".patrimony-overview-chart{height:410px" in styles
    assert ".patrimony-category-chart{height:410px;max-width:none" in styles
    assert ".patrimony-overview-chart{height:360px}" in styles
    assert ".patrimony-category-chart{height:360px}" in styles
    assert ".patrimony-category-chart{height:295px}" in styles
    assert ".patrimony-overview-chart{height:295px}" in styles


def test_patrimony_overview_legend_uses_the_same_scroll_behavior_as_category_legends():
    styles = block_after(HTML, '<style id="v7-0-38-patrimony-large-donuts-and-filters">', "</style>")
    assert ".patrimony-overview-list{display:grid;gap:0;min-width:0;max-height:440px;overflow:auto" in styles
    assert ".patrimony-asset-list{display:grid;gap:0;min-width:0;max-height:440px;overflow:auto" in styles
    assert "overscroll-behavior:contain" in styles
    assert "scrollbar-width:thin" in styles


def test_fii_types_and_segments_are_normalized_to_portuguese_labels():
    helpers = block_after(HTML, "function patrimonyClassificationKey(value)", "function patrimonyClassification(item)")
    for label in ("Fundo de Tijolo", "Fundo de Papel", "Híbrido",
                  "Títulos e Valores Mobiliários", "Logístico / Indústria / Galpões",
                  "Shoppings / Varejo"):
        assert label in helpers
    assert "patrimonyFiiTypeLabel(fundType)" in HTML
    assert "patrimonyFiiSegmentLabel(segment)" in HTML
    assert "stocks:'Ações Internacionais'" in HTML
    assert "reit:'Fundos Imobiliários Internacionais'" in HTML
