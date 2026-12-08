from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")
MAIN = (ROOT / "app/main.py").read_text(encoding="utf-8")


def block_after(source, start_marker, end_marker):
    start = source.index(start_marker)
    end = source.index(end_marker, start + len(start_marker))
    return source[start:end]


def test_patrimony_overview_has_reference_filters_and_ideal_position_switch():
    markup = block_after(HTML, '<section id="page-patrimonio"', '<section id="page-distribuicao"')
    assert 'id="patrimonyOverviewFilters"' in markup
    assert 'id="patrimonyIdealChart"' in markup
    renderer = block_after(HTML, "function patrimonyOverviewFilterMarkup()", "function patrimonyCategoryFilterMarkup(")
    for label in ("Tipo de ativos", "Exposição ao exterior", "Ativos"):
        assert label in renderer
    assert "Exibir posição ideal" in renderer
    assert "setPatrimonyOverviewMode" in renderer


def test_stock_and_fii_cards_have_independent_grouping_filters_and_ideal_charts():
    filters = block_after(HTML, "function patrimonyCategoryFilterMarkup(", "function patrimonyOverviewLegendMarkup(")
    assert "Consolidado" in filters
    assert "Por setor" in filters
    assert "Por tipo" in filters
    assert "Por segmento" in filters
    assert "setPatrimonyCategoryView" in filters
    assert "setPatrimonyCategoryIdeal" in filters
    draw = block_after(HTML, "function renderPatrimonyDashboard(){", "\nlet returnPageInitialized=false;")
    assert "patrimonyCategoryGroups(group,key,mode)" in draw
    assert "summary_ideal_pct_cache" in HTML
    assert "patrimonyClassificationsLoaded" not in HTML or "ensurePatrimonyClassificationsLoaded" in HTML


def test_patrimony_classification_is_fetched_from_market_metadata_and_not_guessed():
    assert "@app.route('/api/patrimonio/classificacoes', methods=['POST'])" in MAIN
    endpoint = block_after(MAIN, "@app.route('/api/patrimonio/classificacoes'", "@app.route('/api/favoritos'")
    assert "_variable_quote_list('acao', '', 2000)" in endpoint
    assert "_variable_fii_list(ticker, 5, 'totalInvestors')" in endpoint
    assert "'setor':" in MAIN and "'segmento':" in MAIN


def test_asset_class_doughnuts_are_visibly_larger_and_support_two_chart_mode():
    styles = block_after(HTML, '<style id="v7-0-38-patrimony-chart-filters">', '</style>')
    assert ".patrimony-category-chart{height:340px;max-width:none;width:100%" in styles
    assert ".patrimony-category-charts.has-ideal{grid-template-columns:repeat(2,minmax(0,1fr))}" in styles
    assert ".patrimony-category-content{grid-template-columns:minmax(480px,1.45fr)" in styles


def test_quote_classification_survives_local_price_cache_reload():
    persist = block_after(MAIN, "def _save_last_valid_quote(", "def cotacao(")
    assert "'sector':" in persist
    assert "'subsector':" in persist
    assert "'fundType':" in persist

def test_missing_stock_and_fii_classification_fields_use_investidor10_fallback():
    endpoint = block_after(MAIN, "@app.route('/api/patrimonio/classificacoes'", "@app.route('/api/favoritos'")
    assert "_favorite_investidor10_classifications('acao', ticker)" in endpoint
    assert "_favorite_investidor10_classifications('fii', ticker)" in endpoint
    assert "if not classification['setor'] or not classification['segmento']" in endpoint
    assert "if not classification['segmento'] or not classification['tipo_fii']" in endpoint
    assert "cache_ttl=15 * 60" in MAIN
    assert "stale_ttl=30 * 86400" in MAIN

