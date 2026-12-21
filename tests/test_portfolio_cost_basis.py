"""Regression tests for the portfolio evolution chart's invested-capital basis."""
import ast
from datetime import date
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)
HELPER_NODE = next(
    node for node in TREE.body
    if isinstance(node, ast.FunctionDef) and node.name == "_market_cost_basis_at_date"
)
NAMESPACE = {"date": date}
exec(compile(ast.Module(body=[HELPER_NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), NAMESPACE)
market_cost_basis = NAMESPACE["_market_cost_basis_at_date"]

POSITION_PURCHASE_COST_NODE = next(
    node for node in TREE.body
    if isinstance(node, ast.FunctionDef) and node.name == "_position_purchase_cost"
)
exec(compile(ast.Module(body=[POSITION_PURCHASE_COST_NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), NAMESPACE)
position_purchase_cost = NAMESPACE["_position_purchase_cost"]

POSITION_AVERAGE_PRICE_NODE = next(
    node for node in TREE.body
    if isinstance(node, ast.FunctionDef) and node.name == "_position_average_purchase_price"
)
exec(compile(ast.Module(body=[POSITION_AVERAGE_PRICE_NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), NAMESPACE)
position_average_purchase_price = NAMESPACE["_position_average_purchase_price"]

POSITION_PRICED_QUANTITY_NODE = next(
    node for node in TREE.body
    if isinstance(node, ast.FunctionDef) and node.name == "_position_priced_quantity"
)
exec(compile(ast.Module(body=[POSITION_PRICED_QUANTITY_NODE], type_ignores=[]), str(ROOT / "app" / "main.py"), "exec"), NAMESPACE)
position_priced_quantity = NAMESPACE["_position_priced_quantity"]


class AveragePurchasePriceTests(unittest.TestCase):
    def test_original_pluggy_cost_is_only_a_fallback_when_ledger_has_no_cost(self):
        self.assertAlmostEqual(
            position_average_purchase_price(91, 0, 1277.64), 14.04, places=2
        )
        self.assertAlmostEqual(
            position_average_purchase_price(15, 300, 1277.64), 20.0, places=2
        )
        self.assertEqual(position_average_purchase_price(0, 0, 1277.64), 0.0)

    def test_manual_and_pluggy_buys_are_combined_and_sales_keep_the_average_price(self):
        quantity, purchase_cost = position_purchase_cost(0, 0, [
            {"lado": "compra", "quantidade": 10, "preco": 10, "detalhes": '{"origem":"manual"}'},
            {"lado": "compra", "quantidade": 10, "preco": 20, "detalhes": '{"origem":"Pluggy"}'},
            {"lado": "venda", "quantidade": 5, "preco": 30, "detalhes": '{"origem":"Pluggy"}'},
        ])
        self.assertEqual(quantity, 15)
        self.assertAlmostEqual(purchase_cost, 225)
        self.assertAlmostEqual(purchase_cost / quantity, 15)

    def test_later_purchase_averages_with_remaining_cost_after_partial_sale(self):
        quantity, purchase_cost = position_purchase_cost(20, 300, [
            {"lado": "venda", "quantidade": 5, "preco": 30},
            {"lado": "compra", "quantidade": 5, "preco": 12},
        ])
        self.assertEqual(quantity, 20)
        self.assertAlmostEqual(purchase_cost, 285)
        self.assertAlmostEqual(purchase_cost / quantity, 14.25)

    def test_dashboard_uses_combined_ledger_not_pluggy_only_history(self):
        self.assertIn("_position_purchase_cost_for_ticker(ticker)", SOURCE)
        self.assertIn("known_cost_quantity", SOURCE)
        self.assertNotIn("_pluggy_average_purchase_price", SOURCE)

    def test_unpriced_baseline_does_not_dilute_average_of_known_purchases(self):
        average = position_average_purchase_price(
            110, 200, known_cost_quantity=10
        )
        self.assertEqual(average, 20.0)

    def test_pluggy_original_principal_is_divided_only_by_units_with_known_cost(self):
        average = position_average_purchase_price(
            110, 0, 1000, known_cost_quantity=0, fallback_quantity=10
        )
        self.assertEqual(average, 100.0)

    def test_sales_consume_unpriced_baseline_before_costed_purchases(self):
        priced_quantity = position_priced_quantity(100, 0, [
            {"lado": "compra", "quantidade": 10, "preco": 20},
            {"lado": "venda", "quantidade": 5, "preco": 25},
        ])
        self.assertEqual(priced_quantity, 10.0)

    def test_sales_reduce_costed_quantity_after_unpriced_baseline_is_exhausted(self):
        priced_quantity = position_priced_quantity(100, 0, [
            {"lado": "compra", "quantidade": 10, "preco": 20},
            {"lado": "venda", "quantidade": 105, "preco": 25},
        ])
        self.assertEqual(priced_quantity, 5.0)


class SaleCostRemovalTests(unittest.TestCase):
    def test_rebuy_after_full_sale_starts_a_new_average(self):
        quantity, cost = position_purchase_cost(0, 0, [
            {"lado": "compra", "quantidade": 100, "preco": 10},
            {"lado": "venda", "quantidade": 100, "preco": 15},
            {"lado": "compra", "quantidade": 10, "preco": 20},
        ])
        self.assertEqual((quantity, cost), (10, 200))

    def test_selling_unpriced_units_first_keeps_known_cost(self):
        quantity, cost = position_purchase_cost(100, 0, [
            {"lado": "compra", "quantidade": 10, "preco": 20},
            {"lado": "venda", "quantidade": 105, "preco": 25},
        ])
        self.assertEqual(quantity, 5)
        self.assertAlmostEqual(cost, 100)

    def test_irpf_processes_same_day_buys_before_sales(self):
        self.assertIn(
            "AND data>? AND data<=? \"\n        \"ORDER BY data,CASE WHEN lado='compra' THEN 0 ELSE 1 END,id",
            SOURCE,
        )


def operation(op_id, day, side, qty, price, costs=0.0, ticker="ABC3"):
    return {
        "id": op_id,
        "_date": date.fromisoformat(day),
        "_ticker": ticker,
        "lado": side,
        "_quantity": float(qty),
        "_price": float(price),
        "_costs": float(costs),
    }


class PortfolioCostBasisTests(unittest.TestCase):
    def test_sale_reduces_invested_capital_by_average_cost_not_sale_proceeds(self):
        ops = [
            operation(1, "2026-01-10", "compra", 10, 10),
            operation(2, "2026-02-10", "compra", 10, 20),
            operation(3, "2026-03-10", "venda", 5, 30),
        ]
        actual = market_cost_basis(ops, {}, None, date(2026, 3, 31), {"ABC3"})
        self.assertAlmostEqual(actual, 225.0, places=2)

    def test_snapshot_anchor_reconstructs_prior_basis_and_sales(self):
        ops = [
            operation(1, "2026-05-15", "compra", 50, 12),
            operation(2, "2026-08-10", "venda", 20, 14),
        ]
        snapshot = {"ABC3": {"quantidade": 80, "preco_medio": 10}}
        before_buy = market_cost_basis(ops, snapshot, date(2026, 10, 31), date(2026, 5, 1), {"ABC3"})
        after_buy = market_cost_basis(ops, snapshot, date(2026, 10, 31), date(2026, 7, 1), {"ABC3"})
        at_snapshot = market_cost_basis(ops, snapshot, date(2026, 10, 31), date(2026, 10, 31), {"ABC3"})
        self.assertAlmostEqual(before_buy, 400.0, places=2)
        self.assertAlmostEqual(after_buy, 1000.0, places=2)
        self.assertAlmostEqual(at_snapshot, 800.0, places=2)

    def test_reversing_purchase_removes_actual_purchase_cost_not_later_average(self):
        ops = [
            operation(1, "2026-05-15", "compra", 50, 12),
            operation(2, "2026-08-10", "venda", 20, 14),
        ]
        snapshot = {"ABC3": {"quantidade": 80, "preco_medio": 10}}
        actual = market_cost_basis(ops, snapshot, date(2026, 10, 31), date(2026, 5, 1), {"ABC3"})
        self.assertAlmostEqual(actual, 400.0, places=2)

    def test_post_snapshot_buy_and_sale_preserve_average_cost_basis(self):
        ops = [
            operation(1, "2026-11-05", "compra", 10, 15),
            operation(2, "2026-11-12", "venda", 5, 20),
        ]
        snapshot = {"ABC3": {"quantidade": 80, "preco_medio": 10}}
        actual = market_cost_basis(ops, snapshot, date(2026, 10, 31), date(2026, 11, 30), {"ABC3"})
        self.assertAlmostEqual(actual, 897.222222, places=2)

    def test_fully_sold_position_has_zero_remaining_cost_basis(self):
        ops = [
            operation(1, "2026-01-10", "compra", 10, 10),
            operation(2, "2026-02-10", "venda", 10, 20),
        ]
        actual = market_cost_basis(ops, {}, None, date(2026, 2, 28), {"ABC3"})
        self.assertAlmostEqual(actual, 0.0, places=2)

    def test_fixed_income_ticker_is_excluded_from_market_basis(self):
        ops = [operation(1, "2026-01-10", "compra", 10, 10)]
        actual = market_cost_basis(ops, {}, None, date(2026, 1, 31), set())
        self.assertEqual(actual, 0.0)

    def test_sale_without_known_acquisition_cost_is_marked_unknown_not_sale_price(self):
        ops = [operation(1, "2026-02-10", "venda", 5, 30)]
        result = market_cost_basis(ops, {}, None, date(2026, 2, 28), {"ABC3"}, include_details=True)
        self.assertEqual(result["basis"], 0.0)
        self.assertEqual(result["basis_by_ticker"]["ABC3"], 0.0)
        self.assertEqual(result["unknown_tickers"], ["ABC3"])

    def test_sale_larger_than_known_position_marks_cost_incomplete(self):
        ops = [
            operation(1, "2026-01-10", "compra", 3, 10),
            operation(2, "2026-02-10", "venda", 5, 30),
        ]
        result = market_cost_basis(ops, {}, None, date(2026, 2, 28), {"ABC3"}, include_details=True)
        self.assertEqual(result["unknown_tickers"], ["ABC3"])
        self.assertAlmostEqual(result["basis"], 0.0, places=2)



if __name__ == "__main__":
    unittest.main()
