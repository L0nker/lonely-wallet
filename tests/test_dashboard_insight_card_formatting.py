from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


class DashboardInsightCardFormattingTests(unittest.TestCase):
    def test_insight_titles_match_stat_label_typography(self):
        self.assertIn('.position-insights .insight-title{', HTML)
        block = HTML.split('.position-insights .insight-title{', 1)[1].split('}', 1)[0]
        self.assertIn('color:var(--muted)', block)
        self.assertIn('font-size:12px', block)
        self.assertIn('font-weight:400', block)
        self.assertIn('min-height:18px', block)

    def test_all_insight_cards_use_stat_card_padding(self):
        self.assertIn('.position-insights > .insight-card{\n  padding:18px 20px;\n}', HTML)

    def test_latest_assets_card_has_consistent_list_spacing(self):
        self.assertIn('.position-insights .insight-recent-card .insight-recent-list{\n  margin-top:8px;', HTML)
        self.assertIn('.position-insights .insight-recent-card .insight-recent-row{\n  min-height:40px;\n  padding:8px 0;', HTML)

    def test_highlight_columns_have_symmetric_horizontal_insets(self):
        self.assertIn('.position-insights .insight-split{', HTML)
        split = HTML.split('.position-insights .insight-split{', 1)[1].split('}', 1)[0]
        self.assertIn('padding-left:0', split)
        self.assertIn('padding-right:0', split)
        self.assertIn('.position-insights .insight-highlight-column{', HTML)
        column = HTML.split('.position-insights .insight-highlight-column{', 1)[1].split('}', 1)[0]
        self.assertIn('padding-left:0', column)
        self.assertIn('padding-right:0', column)

    def test_latest_assets_list_balances_vertical_spacing(self):
        self.assertIn('justify-content:space-evenly', HTML)
        self.assertIn('flex:1 1 0', HTML)
        self.assertIn('align-items:center', HTML)

    def test_all_four_insight_cards_keep_equal_top_and_bottom_spacing(self):
        assert 'id="v7-0-29-insight-cards-balanced-vertical-spacing"' in HTML
        start = HTML.index('<style id="v7-0-29-insight-cards-balanced-vertical-spacing">')
        end = HTML.index('</style>', start)
        block = HTML[start:end]
        assert 'padding-top:18px!important;' in block
        assert 'padding-bottom:18px!important;' in block
        assert '.insight-recent-card .insight-recent-list' in block
        assert 'justify-content:space-between!important;' in block
        assert 'min-height:max-content!important;' in block
        assert 'flex:0 0 auto!important;' in block
        assert '.insight-recent-row:last-child' in block
        assert '.insight-ranking-split' in block
        assert 'padding-top:10px!important;' in block
        assert 'padding-bottom:0!important;' in block
        assert '.insight-profit-links' in block
        assert '.insight-action' in block
        assert 'margin-bottom:0!important;' in block

    def test_target_cards_are_all_present(self):
        for title in ('Destaques da carteira', 'Posições', 'Oportunidades de compra'):
            self.assertIn(f'<div class="insight-title">{title}', HTML)

    def test_highlight_best_and_worst_positions_use_opposite_edges(self):
        self.assertIn('.position-insights .insight-highlight-column:first-child{', HTML)
        self.assertIn('.position-insights .insight-highlight-column:nth-child(2){', HTML)
        right = HTML.split('.position-insights .insight-highlight-column:nth-child(2){', 1)[1].split('}', 1)[0]
        self.assertIn('align-items:flex-end', right)
        self.assertIn('text-align:right', right)

    def test_highlights_show_up_to_two_best_and_two_worst_without_duplicates(self):
        start = HTML.index("function renderPositionInsights(rows){")
        end = HTML.index("\nfunction ", start + 1)
        renderer = HTML[start:end]
        self.assertIn("const bestCount=Math.min(2,sorted.length);", renderer)
        self.assertIn("const bestPositions=sorted.slice(0,bestCount);", renderer)
        self.assertIn("const selectedBest=new Set(bestPositions);", renderer)
        self.assertIn("const worstPositions=sorted.slice().reverse().filter(item=>!selectedBest.has(item)).slice(0,2);", renderer)
        self.assertIn("bestPositions.map(renderPositionHighlight)", renderer)
        self.assertIn("worstPositions.map(renderPositionHighlight)", renderer)
        self.assertIn("Melhores posições", renderer)
        self.assertIn("Piores posições", renderer)

    def test_highlight_pills_follow_the_actual_return_sign(self):
        self.assertIn("const signClass=positive?'positive':'negative';", HTML)
        self.assertIn("const arrow=mobileSafeArrowSvg(positive?'up-right':'down-right');", HTML)
        self.assertIn("function mobileSafeArrowSvg(direction='up-right',extraClass='')", HTML)
        self.assertIn('stroke="currentColor"', HTML)
        self.assertIn(".position-insights .insight-ranking-item .insight-highlight-pill", HTML)

    def test_highlight_tooltips_use_themed_floating_tooltip_not_native_title(self):
        start = HTML.index("function renderPositionInsights(rows){")
        end = HTML.index("\nfunction ", start + 1)
        renderer = HTML[start:end]
        self.assertIn('data-hint="${safeTitle}"', renderer)
        self.assertIn('onmouseenter="showVariationMoneyTooltip(event,this)"', renderer)
        self.assertIn('onmousemove="moveVariationMoneyTooltip(event,this)"', renderer)
        self.assertIn('onmouseleave="hideVariationMoneyTooltip()"', renderer)
        self.assertIn('onfocus="showVariationMoneyTooltip(event,this)"', renderer)
        self.assertIn('onblur="hideVariationMoneyTooltip()"', renderer)
        self.assertNotIn('title="${escapeHTML(title)}"', renderer)
        self.assertIn('.position-insights .insight-highlight-pill { cursor: default !important; }', HTML)
        self.assertIn('.variation-money-floating-tooltip {', HTML)

    def test_recent_asset_details_use_a_date_anchored_themed_tooltip(self):
        start = HTML.index('<style id="v7-0-29-recent-assets-date-tooltip">')
        end = HTML.index('</style>', start)
        block = HTML[start:end]
        self.assertIn('grid-template-columns:minmax(0,1fr) max-content!important;', block)
        self.assertIn('cursor:default!important;', block)
        self.assertIn('text-align:right!important;', block)
        self.assertIn('data-app-tooltip="${recentTooltipLabel(asset)}"', HTML)

    def test_top_summary_cards_have_balanced_vertical_padding(self):
        start = HTML.index('<style id="v7-0-29-summary-top-cards-balanced-spacing">')
        end = HTML.index('</style>', start)
        block = HTML[start:end]
        self.assertIn('padding-top:18px!important;', block)
        self.assertIn('padding-bottom:18px!important;', block)
        self.assertIn('.top-dividend-payers-card .insight-recent-list', block)
        self.assertIn('justify-content:space-evenly!important;', block)

    def test_circular_chart_tooltips_render_outside_canvas(self):
        self.assertIn('function renderFloatingDoughnutTooltip(context)', HTML)
        self.assertIn('position:fixed!important;z-index:2147483600!important', HTML)
        chart_factory = HTML[HTML.index('function chart(id,type,data,options={})'):HTML.index('function stat(', HTML.index('function chart(id,type,data,options={}'))]
        self.assertIn("type==='doughnut'||type==='pie'", chart_factory)
        self.assertIn('enabled:false,external:renderFloatingDoughnutTooltip', chart_factory)
        self.assertIn('external:renderFloatingDoughnutTooltip', HTML[HTML.index('launchDistributionChart=new Chart'):HTML.index('function openLaunchDistribution')])

    def test_favorites_and_calculator_share_one_fused_header_shortcut(self):
        self.assertIn('id="favoritesShortcut"', HTML)
        self.assertIn('favorites-calculator-shortcut', HTML)
        self.assertNotIn('id="calculatorShortcut"', HTML)
        self.assertIn('Abrir Favoritos e Calculadora', HTML)
        self.assertIn('onclick="showPage(\'favoritos\')"', HTML)


if __name__ == '__main__':
    unittest.main()
