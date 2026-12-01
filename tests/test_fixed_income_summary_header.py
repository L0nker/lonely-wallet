from pathlib import Path
import unittest

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")

class FixedIncomeSummaryHeaderTests(unittest.TestCase):
    def test_summary_uses_all_category_rows(self):
        self.assertIn("getFixedIncomeDiscountSummary(allCategoryItems)", HTML)
        self.assertIn("rows.reduce((sum,item)=>sum+Number(item.saldo_com_descontos),0)", HTML)

    def test_discount_total_is_before_asset_count_like_reference(self):
        marker = 'const categoryLeadingMarkup=cat.key===\'renda_fixa\''
        self.assertIn(marker, HTML)
        self.assertIn('<span class="fixed-income-leading-group">${categoryTitleMarkup}${fixedIncomeDiscountMetric}</span>', HTML)
        self.assertIn('repeat(5,minmax(105px,.85fr)) 26px!important', HTML)

    def test_fixed_income_header_class_is_applied(self):
        self.assertIn("' fixed-income-category-head'", HTML)
        self.assertIn(".asset-category-head.fixed-income-category-head", HTML)

    def test_fixed_income_uses_shared_metric_columns(self):
        self.assertIn('.summary-position-groups .summary-category-toggle.fixed-income-category-head{', HTML)
        self.assertIn('repeat(5,minmax(105px,.85fr)) 26px!important', HTML)
        self.assertIn('.asset-category-head.fixed-income-category-head{', HTML)
        self.assertIn('repeat(5,minmax(105px,.85fr)) 26px!important', HTML)
        self.assertIn('justify-content:space-between!important', HTML)

    def test_fixed_income_header_does_not_force_extra_height(self):
        self.assertIn('min-height:0!important;', HTML)
        self.assertNotIn('min-height:86px', HTML)

    def test_category_move_tooltips_use_project_style_instead_of_native_title(self):
        self.assertIn('data-tip="Mover ${cat.name} para cima"', HTML)
        self.assertIn('data-tip="Mover ${cat.name} para baixo"', HTML)
        self.assertIn('.position-category-arrow[data-tip]::after', HTML)
        self.assertNotIn('class="position-category-arrow" title="Mover ${cat.name}', HTML)

    def test_proventos_card_uses_received_and_confirmed_totals_separately(self):
        self.assertIn('brl(provDash.total_12m||0)', HTML)
        self.assertIn('brl(provDash.total_confirmado_12m??provDash.total_12m??0)', HTML)

    def test_unknown_line_displays_placeholder_instead_of_partial_sum(self):
        self.assertIn("value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))", HTML)
        self.assertIn("fixedIncomeDiscountSummary.complete?brl(fixedIncomeDiscountSummary.total):'—'", HTML)

if __name__ == "__main__":
    unittest.main()
