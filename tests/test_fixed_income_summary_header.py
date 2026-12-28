from pathlib import Path
import unittest

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")

class FixedIncomeSummaryHeaderTests(unittest.TestCase):
    def test_summary_uses_all_category_rows(self):
        self.assertIn("getFixedIncomeDiscountSummary(allCategoryItems)", HTML)
        self.assertIn("rows.reduce((sum,item)=>sum+Number(item.saldo_com_descontos),0)", HTML)

    def test_discounted_total_is_a_tooltip_on_shared_total_value(self):
        self.assertIn('const fixedIncomeRealTooltip=fixedIncomeDiscountSummary.complete', HTML)
        self.assertIn('class="fixed-income-total-value-tooltip" data-app-tooltip=', HTML)
        self.assertIn('Valor total com desconto', HTML)
        self.assertNotIn('fixedIncomeDiscountSubmetric', HTML)
        self.assertNotIn('fixed-income-discount-submetric', HTML)
        self.assertNotIn('fixed-income-leading-group', HTML[HTML.index("function renderPositionGroups("):HTML.index("// Os controles ficam em uma coluna própria")])

    def test_fixed_income_header_does_not_create_a_separate_grid(self):
        block = HTML.split('<style id="v7-0-21-summary-category-alignment">', 1)[1].split("</style>", 1)[0]
        self.assertIn('.summary-position-groups .summary-category-toggle,', block)
        self.assertIn('repeat(5,minmax(76px,.7fr)) 26px', block)
        self.assertNotIn('fixed-income-category-head', block)

    def test_category_move_tooltips_use_project_style_instead_of_native_title(self):
        self.assertIn('data-tip="Mover ${safeCategoryName} para cima"', HTML)
        self.assertIn('data-tip="Mover ${safeCategoryName} para baixo"', HTML)
        self.assertIn('.position-category-arrow[data-tip]::after', HTML)
        self.assertNotIn('class="position-category-arrow" title="Mover ${cat.name}', HTML)

    def test_proventos_card_uses_received_and_confirmed_totals_separately(self):
        self.assertIn('brl(provDash.total_12m||0)', HTML)
        self.assertIn('brl(provDash.total_confirmado_12m??provDash.total_12m??0)', HTML)

    def test_unknown_line_displays_placeholder_instead_of_partial_sum(self):
        self.assertIn("value!==null&&value!==undefined&&value!==''&&Number.isFinite(Number(value))", HTML)
        self.assertIn("'Valor total com desconto\\nIndisponível: faltam dados suficientes para calcular o saldo após descontos.'", HTML)

if __name__ == "__main__":
    unittest.main()
