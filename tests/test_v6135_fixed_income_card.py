from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")


class FixedIncomeCompactCardTests(unittest.TestCase):
    def test_summary_table_contains_only_asset_and_two_profit_columns(self):
        self.assertIn("const fixedIncomeSummaryColumns=['ticker','lucro_bruto_rf','lucro_liquido_rf']", HTML)
        self.assertIn("['lucro_bruto_rf','Lucro bruto'", HTML)
        self.assertIn("['lucro_liquido_rf','Lucro líquido'", HTML)

    def test_header_contains_only_gross_and_net_profit_metrics(self):
        marker = "const categoryMetrics=cat.key==='renda_fixa'"
        self.assertIn(marker, HTML)
        self.assertIn("Lucro bruto<b", HTML)
        self.assertIn("Lucro líquido<b", HTML)
        self.assertNotIn("Valor total com descontos<b", HTML)

    def test_header_uses_compact_grid_and_matching_vertical_padding(self):
        self.assertIn("grid-template-columns:minmax(0,1.35fr) repeat(2,minmax(0,.72fr)) 26px", HTML)
        self.assertIn("gap:12px;padding:15px 4px", HTML)
        self.assertIn("grid-template-columns:minmax(0,1fr) repeat(2,minmax(0,.72fr)) 20px", HTML)

    def test_expanded_table_fits_inside_card_without_horizontal_overflow(self):
        self.assertIn("data-fixed-income-summary=\"true\"]", HTML)
        self.assertIn("min-width:0!important;table-layout:fixed!important", HTML)
        self.assertIn("overflow-x:hidden!important", HTML)

    def test_gross_and_net_profit_use_actual_brl_values(self):
        self.assertIn("Number(i.variacao_valor)", HTML)
        self.assertIn("Number(i.saldo_com_descontos)-Number(i.investido)", HTML)
        self.assertIn("fixedIncomeDiscountSummary.total-fixedIncomeInvested", HTML)

    def test_readme_documents_simplified_card(self):
        self.assertIn("Destaques da versão 6.1.35", README)
        self.assertIn("somente **Lucro bruto** e **Lucro líquido**", README)


if __name__ == "__main__":
    unittest.main()
