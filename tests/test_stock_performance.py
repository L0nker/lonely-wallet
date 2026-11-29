import unittest
from datetime import date

from app.stock_performance import calculate_asset_performance


class AssetPerformanceTests(unittest.TestCase):
    def _history(self, start_year=2016, start_month=10, end_year=2026, end_month=10):
        rows = []
        year, month = start_year, start_month
        index = 0
        while (year, month) <= (end_year, end_month):
            # Synthetic monthly adjusted-close points, deterministic for tests.
            rows.append({"date": f"{year:04d}-{month:02d}-28", "close": 100 + index * 1.5})
            index += 1
            month += 1
            if month > 12:
                year += 1
                month = 1
        return rows

    def _ipca(self, start="201611", end="202610", rate=0.4):
        rates = {}
        year, month = int(start[:4]), int(start[4:])
        end_year, end_month = int(end[:4]), int(end[4:])
        while (year, month) <= (end_year, end_month):
            rates[f"{year:04d}{month:02d}"] = rate
            month += 1
            if month > 12:
                year += 1
                month = 1
        return rates

    def test_returns_nominal_and_real_for_all_periods_with_complete_history(self):
        history = self._history()
        result = calculate_asset_performance(
            history, self._ipca(), currency="BRL", inflation_source="IBGE/SIDRA · IPCA"
        )
        self.assertEqual(len(result["periods"]), 6)
        self.assertEqual(result["periods"][-1]["label"], "10 anos")
        self.assertIsNotNone(result["periods"][0]["nominal"])
        self.assertIsNotNone(result["periods"][0]["real"])
        self.assertLess(result["periods"][0]["real"], result["periods"][0]["nominal"])
        self.assertTrue(result["real_available"])

    def test_missing_inflation_month_does_not_invent_real_return(self):
        rates = self._ipca()
        rates.pop("202605")
        result = calculate_asset_performance(
            self._history(), rates, currency="BRL", inflation_source="IBGE/SIDRA"
        )
        # Longer periods include the omitted month and must remain unavailable in real terms.
        ten_year = result["periods"][-1]
        self.assertIsNotNone(ten_year["nominal"])
        self.assertIsNone(ten_year["real"])
        self.assertIn("incompleta", ten_year["reason"])

    def test_history_shorter_than_period_does_not_extrapolate(self):
        history = self._history(2025, 1, 2026, 10)
        result = calculate_asset_performance(
            history, self._ipca("202502", "202610"), currency="BRL"
        )
        self.assertIsNotNone(result["periods"][0]["nominal"])
        self.assertIsNone(result["periods"][-1]["nominal"])
        self.assertIn("Histórico insuficiente", result["periods"][-1]["reason"])

    def test_usd_requires_cpi_u_source_for_real_returns(self):
        result = calculate_asset_performance(
            self._history(), self._ipca(), currency="USD", inflation_source="BLS CPI-U"
        )
        self.assertIsNotNone(result["periods"][0]["real"])
        self.assertIn("BLS CPI-U", result["inflation_source"])


if __name__ == "__main__":
    unittest.main()
