from pathlib import Path
import unittest

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")

class FixedIncomeSummaryHeaderTests(unittest.TestCase):
    def test_summary_uses_all_category_rows(self):
        self.assertIn("getFixedIncomeDiscountSummary(allCategoryItems)", HTML)
        self.assertIn("rows.reduce((sum,item)=>sum+Number(item.saldo_com_descontos),0)", HTML)

    def test_header_shows_only_gross_and_net_profit(self):
        marker = "const categoryMetrics=cat.key==='renda_fixa'"
        self.assertIn(marker, HTML)
        self.assertIn('Lucro bruto<b', HTML)
        self.assertIn('Lucro líquido<b', HTML)
        self.assertNotIn('Valor total com descontos<b', HTML)

    def test_fixed_income_header_class_is_applied(self):
        self.assertIn("' fixed-income-category-head'", HTML)
        self.assertIn(".asset-category-head.fixed-income-category-head", HTML)

    def test_fixed_income_header_matches_standard_category_card_height_and_width(self):
        self.assertIn('grid-template-columns:minmax(0,1.35fr) repeat(2,minmax(0,.72fr)) 26px', HTML)
        self.assertIn('gap:12px;padding:15px 4px', HTML)
        self.assertIn('min-width:0;min-height:0;height:auto', HTML)
        self.assertIn('min-width:0!important;table-layout:fixed!important', HTML)
        self.assertIn('overflow-x:hidden!important', HTML)

    def test_category_move_tooltips_use_project_style_instead_of_native_title(self):
        self.assertIn('data-tip="Mover ${cat.name} para cima"', HTML)
        self.assertIn('data-tip="Mover ${cat.name} para baixo"', HTML)
        self.assertIn('.position-category-arrow[data-tip]::after', HTML)
        self.assertNotIn('class="position-category-arrow" title="Mover ${cat.name}', HTML)

    def test_proventos_card_uses_received_and_confirmed_totals_separately(self):
        self.assertIn('brl(provDash.total_12m||0)', HTML)
        self.assertIn('brl(provDash.total_confirmado_12m??provDash.total_12m??0)', HTML)

    def test_unknown_line_displays_placeholder_instead_of_partial_net_profit(self):
        self.assertIn("value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))", HTML)
        self.assertIn('fixedIncomeNetProfit=fixedIncomeNetComplete?fixedIncomeDiscountSummary.total-fixedIncomeInvested:null', HTML)

if __name__ == "__main__":
    unittest.main()
