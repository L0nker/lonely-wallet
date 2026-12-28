import unittest
from datetime import date, timedelta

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
        self.assertIn("incompleta", ten_year["real_reason"])

    def test_history_shorter_than_period_does_not_extrapolate(self):
        history = self._history(2025, 1, 2026, 10)
        result = calculate_asset_performance(
            history, self._ipca("202502", "202610"), currency="BRL"
        )
        self.assertIsNotNone(result["periods"][0]["nominal"])
        self.assertIsNone(result["periods"][-1]["nominal"])
        self.assertIn("Histórico insuficiente", result["periods"][-1]["reason"])

    def test_performance_uses_latest_quote_date_and_raw_traded_close(self):
        history = [
            {"date": "2025-11-27", "close": 80.0, "raw_close": 100.0},
            {"date": "2026-08-27", "close": 100.0, "raw_close": 130.0},
            {"date": "2026-10-27", "close": 110.0, "raw_close": 150.0},
            {"date": "2026-11-27", "close": 90.0, "raw_close": 125.0},
        ]
        rates = self._ipca("202512", "202610", rate=0.0)
        result = calculate_asset_performance(
            history, rates, currency="BRL", end_date="2026-11-27", current_price=165.0,
            inflation_source="IBGE/SIDRA · IPCA"
        )
        self.assertEqual(result["reference_date"], "2026-11-27")
        self.assertEqual(result["reference_price"], 165.0)
        one_month = result["periods"][0]
        self.assertEqual(one_month["start_date"], "2026-10-27")
        self.assertEqual(one_month["start_price"], 150.0)
        self.assertAlmostEqual(one_month["nominal"], 10.0, places=4)
        # The adjusted close (110) is deliberately different and must not be used.
        self.assertNotAlmostEqual(one_month["nominal"], ((165.0 / 110.0) - 1) * 100, places=2)

    def test_performance_does_not_move_end_date_back_to_last_inflation_month(self):
        history = [
            {"date": "2026-10-27", "close": 50.0, "raw_close": 50.0},
            {"date": "2026-11-27", "close": 60.0, "raw_close": 60.0},
        ]
        rates = {"202610": 0.2}
        result = calculate_asset_performance(
            history, rates, currency="BRL", end_date="2026-11-27", current_price=60.0,
            inflation_source="IBGE/SIDRA · IPCA"
        )
        self.assertEqual(result["reference_date"], "2026-11-27")
        self.assertAlmostEqual(result["periods"][0]["nominal"], 20.0, places=4)

    def test_historical_price_uses_last_trading_day_before_target_not_future_close(self):
        history = [
            {"date": "2026-10-28", "close": 50.0, "raw_close": 50.0},
            {"date": "2026-10-30", "close": 60.0, "raw_close": 60.0},
            {"date": "2026-11-27", "close": 70.0, "raw_close": 70.0},
        ]
        result = calculate_asset_performance(
            history, {}, currency="USD", end_date="2026-11-29", current_price=70.0
        )
        self.assertEqual(result["periods"][0]["start_date"], "2026-10-28")
        self.assertEqual(result["periods"][0]["start_price"], 50.0)
        self.assertAlmostEqual(result["periods"][0]["nominal"], 40.0, places=4)

    def test_performance_uses_adjusted_prices_for_total_return_when_complete(self):
        history = [
            {"date": "2026-10-27", "close": 120.0, "raw_close": 100.0,
             "adjusted_close": 120.0, "adjusted_close_available": True},
            {"date": "2026-11-27", "close": 132.0, "raw_close": 110.0,
             "adjusted_close": 132.0, "adjusted_close_available": True},
        ]
        result = calculate_asset_performance(
            history, {}, currency="USD", end_date="2026-11-27", current_price=132.0
        )
        one_month = result["periods"][0]
        self.assertEqual(result["return_basis"], "total_return_adjusted")
        self.assertEqual(one_month["start_price"], 120.0)
        self.assertAlmostEqual(one_month["nominal"], 10.0, places=4)
        self.assertNotAlmostEqual(one_month["nominal"], 32.0, places=2)
        self.assertIn("ajustada por proventos e eventos societários", result["message"])

    def test_partial_adjusted_history_falls_back_as_a_whole_to_raw_price_series(self):
        history = [
            {"date": "2026-10-27", "close": 100.0, "raw_close": 100.0,
             "adjusted_close": 100.0, "adjusted_close_available": True},
            {"date": "2026-11-27", "close": 110.0, "raw_close": 110.0,
             "adjusted_close": 110.0, "adjusted_close_available": False},
        ]
        result = calculate_asset_performance(
            history, {}, currency="USD", end_date="2026-11-27", current_price=110.0
        )
        self.assertEqual(result["return_basis"], "price_only_fallback")
        self.assertIn("não disponibilizou série histórica ajustada completa", result["message"])

    def test_usd_requires_cpi_u_source_for_real_returns(self):
        result = calculate_asset_performance(
            self._history(), self._ipca(), currency="USD", inflation_source="BLS CPI-U"
        )
        self.assertIsNotNone(result["periods"][0]["real"])
        self.assertIn("BLS CPI-U", result["inflation_source"])


    def test_invalid_inflation_month_keys_are_ignored(self):
        history = [
            {"date": "2026-10-27", "close": 50.0, "raw_close": 50.0},
            {"date": "2026-11-27", "close": 60.0, "raw_close": 60.0},
        ]
        result = calculate_asset_performance(
            history,
            {"202610": 0.2, "202613": 9.9, "202600": 8.8},
            currency="BRL",
            end_date="2026-11-27",
            current_price=60.0,
            inflation_source="IBGE/SIDRA · IPCA",
        )
        self.assertEqual(result["inflation_reference"], "202610")
        self.assertIsNotNone(result["periods"][0]["real"])



    def test_future_history_candles_do_not_override_today_or_break_adjusted_series(self):
        today = date.today()
        history = [
            {"date": (today - timedelta(days=60)).isoformat(), "close": 50.0,
             "raw_close": 40.0, "adjusted_close": 50.0, "adjusted_close_available": True},
            {"date": (today - timedelta(days=2)).isoformat(), "close": 60.0,
             "raw_close": 48.0, "adjusted_close": 60.0, "adjusted_close_available": True},
            # Um candle futuro sem série ajustada não pode contaminar a referência
            # nem forçar a carteira inteira para o retorno somente por preço.
            {"date": (today + timedelta(days=30)).isoformat(), "close": 900.0,
             "raw_close": 900.0, "adjusted_close_available": False},
        ]
        result = calculate_asset_performance(
            history, {}, currency="USD",
            end_date=(today + timedelta(days=365)).isoformat(),
            current_price=999.0,
        )
        self.assertEqual(result["reference_date"], (today - timedelta(days=2)).isoformat())
        self.assertEqual(result["reference_price"], 60.0)
        self.assertEqual(result["return_basis"], "total_return_adjusted")

    def test_historical_reference_before_first_candle_does_not_fall_forward(self):
        today = date.today()
        requested_end = today - timedelta(days=30)
        history = [
            {"date": (today - timedelta(days=10)).isoformat(), "close": 80.0},
            {"date": (today + timedelta(days=5)).isoformat(), "close": 90.0},
        ]
        result = calculate_asset_performance(
            history, {}, currency="USD",
            end_date=requested_end.isoformat(),
            current_price=100.0,
        )
        self.assertIsNone(result["reference_date"])
        self.assertIsNone(result.get("reference_price"))
        self.assertEqual(result["periods"], [])
        self.assertIn("Histórico de preços insuficiente", result["message"])

    def test_future_reference_date_and_live_price_are_ignored(self):
        today = date.today()
        history = [
            {"date": (today - timedelta(days=60)).isoformat(), "close": 50.0},
            {"date": (today - timedelta(days=2)).isoformat(), "close": 60.0},
        ]
        result = calculate_asset_performance(
            history,
            {},
            currency="USD",
            end_date=(today + timedelta(days=365)).isoformat(),
            current_price=999.0,
        )
        self.assertEqual(result["reference_date"], history[-1]["date"])
        self.assertEqual(result["reference_price"], 60.0)



if __name__ == "__main__":
    unittest.main()
