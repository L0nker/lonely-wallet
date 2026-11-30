from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app/templates/index.html").read_text(encoding="utf-8")

class FixedIncomeTooltipLayoutV6135Tests(unittest.TestCase):
    def test_only_gross_profit_is_shown_for_gross_variation_tooltip(self):
        self.assertIn("return `Lucro bruto: ${gross===null?'—':brl(gross)}`", HTML)

    def test_only_net_profit_is_shown_for_net_profitability_tooltip(self):
        self.assertIn("return `Lucro líquido: ${available?brl(Number(raw)-invested):'—'}`", HTML)

    def test_net_balance_tooltip_does_not_disclose_tax_breakdown(self):
        self.assertIn("? `Lucro líquido: ${brl(Number(i.saldo_com_descontos)-invested)}`", HTML)
        self.assertNotIn("IOF estimado:", HTML)
        self.assertNotIn("IR estimado:", HTML)
        self.assertNotIn("Outros descontos:", HTML)

    def test_fixed_income_header_uses_responsive_width_constrained_grid(self):
        self.assertIn("grid-template-columns:minmax(150px,1.35fr) repeat(6,minmax(0,1fr)) 24px", HTML)
        self.assertIn("width:100%;max-width:100%;min-width:0;min-height:64px", HTML)
        self.assertIn("overflow-wrap:anywhere", HTML)
        self.assertIn("overflow:hidden", HTML)

    def test_summary_fixed_income_table_remains_inside_card(self):
        self.assertIn(".summary-position-groups .asset-category:has(.fixed-income-category-head){width:100%;max-width:100%;min-width:0;overflow:hidden}", HTML)
        self.assertIn(".summary-position-groups .asset-category:has(.fixed-income-category-head) .tablewrap", HTML)
        self.assertIn("overflow-x:auto", HTML)
        self.assertIn('data[data-fixed-income-summary="true"]{\n  min-width:100%!important;', HTML)
        self.assertIn('min-width:1050px!important;', HTML)

if __name__ == "__main__":
    unittest.main()
