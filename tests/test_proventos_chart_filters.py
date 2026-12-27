from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / 'app' / 'templates' / 'index.html').read_text(encoding='utf-8')


class ProventosChartFiltersTests(unittest.TestCase):
    def test_chart_aggregates_filtered_rows(self):
        start = HTML.index('function renderProventosDashboard()')
        end = HTML.index('\nfunction ', start + 12)
        renderer = HTML[start:end]
        self.assertIn('const chartRows=filterProventoRowsByAsset(rows,selectedType,selectedAsset);', renderer)
        self.assertIn('const allChartRows=chartRows.filter(x=>{', renderer)
        self.assertNotIn('const allChartRows=rows.filter(x=>{', renderer)

    def test_type_options_are_limited_to_income_event_categories(self):
        start = HTML.index('function renderProventosDashboard()')
        end = HTML.index('\nfunction ', start + 12)
        renderer = HTML[start:end]
        self.assertIn('const typeMap=new Map();', renderer)
        self.assertIn('rows.forEach(x=>{const kind=getProventoAssetType(x);', renderer)
        self.assertNotIn('new Map((state.itens||[]).map', renderer)

    def test_fixed_income_events_are_excluded_from_page_rows_and_summary(self):
        start = HTML.index('function renderProventosDashboard()')
        end = HTML.index('\nfunction ', start + 12)
        renderer = HTML[start:end]
        self.assertIn('const rows=filterProventoRowsByAsset([...(d.recebidos||[])', renderer)
        self.assertIn('const receivedRows=filterProventoRowsByAsset(d.recebidos||[]);', renderer)

    def test_distribution_and_month_detail_exclude_fixed_income(self):
        self.assertIn("!isFixedIncomeProventoType(getProventoAssetType(x))", HTML)
        self.assertIn("!isFixedIncomeProventoType(kind)&&bucket===key", HTML)

    def test_evolution_period_menu_uses_text_buttons_without_redundant_headings_or_radio_dots(self):
        start = HTML.index('function renderProvChartPeriodMenu(availableYears){')
        end = HTML.index('\nfunction setProvMode(', start)
        menu_builder = HTML[start:end]
        self.assertNotIn('<div class="period-title">Período</div>', menu_builder)
        self.assertNotIn('<div class="period-title">Filtros rápidos</div>', menu_builder)
        self.assertNotIn('<input type="radio" name="provChartPeriodChoice"', menu_builder)
        self.assertIn('<button type="button" role="option"', menu_builder)
        self.assertIn('native-dropdown-option', menu_builder)
        self.assertIn('<div class="period-title">Filtro anual</div>', menu_builder)

    def test_proventos_cards_share_trigger_and_dropdown_option_styles(self):
        shared_trigger = (
            '#page-proventos .prov-chart-period-trigger,'
            '#page-proventos .earnings-history-toolbar .prov-history-trigger,'
            '#page-proventos .my-provents-toolbar .prov-history-trigger'
        )
        shared_options = (
            '#page-proventos .prov-chart-period-menu .native-dropdown-option,'
            '#page-proventos .prov-history-menu .native-dropdown-option,'
            '#page-proventos .my-prov-period-menu .native-dropdown-option'
        )
        self.assertIn('#page-proventos .prov-chart-period-trigger,', HTML)
        self.assertIn('#page-proventos .earnings-history-toolbar .prov-history-trigger,', HTML)
        self.assertIn('#page-proventos .my-provents-toolbar .prov-history-trigger{', HTML)
        self.assertIn('#page-proventos .prov-chart-period-menu .native-dropdown-option,', HTML)
        self.assertIn('#page-proventos .prov-history-menu .native-dropdown-option,', HTML)
        self.assertIn('#page-proventos .my-prov-period-menu .native-dropdown-option{', HTML)
        self.assertIn('background:#9ecbff!important;color:#172033!important;', HTML)


if __name__ == '__main__':
    unittest.main()
