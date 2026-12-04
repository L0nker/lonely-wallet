from pathlib import Path
import unittest

HTML = (Path(__file__).resolve().parents[1] / "app/templates/index.html").read_text(encoding="utf-8")


class PatrimonyDiscountCardTests(unittest.TestCase):
    def test_real_patrimony_replaces_only_fixed_income_gross_total(self):
        self.assertIn("calculatePatrimonyWithDiscountedFixedIncome(state.itens||[],summaryPatrimony)", HTML)
        self.assertIn("return Number((base-fixedGross+discounted.total).toFixed(2));", HTML)
        self.assertIn("const summaryPatrimonyRealReturn=calculatePatrimonyDiscountReturn(summaryPatrimonyWithDiscounts,summaryApplied);", HTML)

    def test_card_shows_real_patrimony_and_invested_value_without_tooltips(self):
        marker = '<div class="card stat patrimony-stat-card">'
        self.assertIn(marker, HTML)
        start = HTML.index(marker)
        end = HTML.index('</div>\n <div class="card stat">', start)
        card = HTML[start:end]
        self.assertLess(card.index('Patrimônio real'), card.index('Valor investido'))
        self.assertIn("${summaryPatrimonyWithDiscounts===null?'—':brl(summaryPatrimonyWithDiscounts)}", card)
        self.assertIn("summaryPatrimonyRealReturn", card)
        self.assertIn("class=\"summary-patrimony-real-variation ${summaryPatrimonyRealReturn>=0?'green':'red'}\"", card)
        self.assertIn("${pct(summaryPatrimonyRealReturn)} ${summaryPatrimonyRealReturn>=0?'▲':'▼'}", card)
        self.assertIn('.summary-investor10>.patrimony-stat-card .summary-patrimony-real-variation{', HTML)
        self.assertIn('${brl(summaryApplied)}', card)
        self.assertNotIn('data-app-tooltip', card)
        self.assertNotIn('tabindex="0"', card)
        self.assertNotIn('Patrimônio com proventos', card)
        self.assertNotIn('patrimony-total-value-hint', card)

    def test_card_uses_same_two_column_detail_pattern_as_total_profit(self):
        self.assertIn('.summary-investor10>.patrimony-stat-card{', HTML)
        self.assertIn('grid-template-columns:repeat(2,minmax(0,1fr));', HTML)
        self.assertIn('.summary-investor10>.patrimony-stat-card>.statdetail:nth-of-type(3){grid-column:1;grid-row:3}', HTML)
        self.assertIn('.summary-investor10>.patrimony-stat-card>.statdetail:nth-of-type(4){grid-column:2;grid-row:3}', HTML)

    def test_summary_card_dimensions_are_not_overridden_by_new_rules(self):
        import re
        css = HTML[HTML.rfind('/* v6.1.40 — detalhes do patrimônio'):]
        rules = re.findall(r"([^{}]+\{[^{}]*\})", css)
        patrimony_rules = [rule for rule in rules if '.patrimony-stat-card' in rule]
        self.assertTrue(patrimony_rules)
        for rule in patrimony_rules:
            self.assertIsNone(re.search(r"(?:^|[;{])\s*(?:min-|max-)?height\s*:", rule, re.M))
            self.assertIsNone(re.search(r"(?:^|[;{])\s*width\s*:", rule, re.M))

    def test_right_detail_column_is_anchored_to_card_right_edge(self):
        self.assertIn('.summary-investor10>.patrimony-stat-card>.statdetail:nth-of-type(4),', HTML)
        self.assertIn('align-items:flex-end;', HTML)
        self.assertIn('text-align:right;', HTML)


if __name__ == "__main__":
    unittest.main()
