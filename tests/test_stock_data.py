import unittest

from app.stock_data import (
    finite_number,
    normalize_stock_date,
    normalize_stock_dividends,
    normalize_stock_history,
    normalize_stock_payload,
)


class StockDataNormalizationTests(unittest.TestCase):
    def test_history_prefers_adjusted_close_sorts_and_deduplicates(self):
        rows = [
            {"date": 1793404800, "close": 40.0, "adjustedClose": 41.0, "volume": 1000},
            {"date": "2026-11-26", "close": 42.0, "adjustedClose": None, "volume": 1200},
            {"date": 1793404800, "close": 43.0, "adjustedClose": 44.0, "volume": 1300},
            {"date": "2026-11-27", "close": 0},
            {"date": "invalid", "close": 10},
        ]
        normalized = normalize_stock_history(rows)
        self.assertEqual(len(normalized), 2)
        self.assertEqual(normalized[0]["close"], 44.0)
        self.assertEqual(normalized[-1]["close"], 42.0)
        self.assertEqual(normalized[-1]["volume"], 1200.0)

    def test_dividends_support_cash_and_stock_events(self):
        normalized = normalize_stock_dividends({
            "cashDividends": [{
                "label": "JCP",
                "paymentDate": "2026-12-20T03:00:00.000Z",
                "lastDatePrior": "2026-11-30T03:00:00.000Z",
                "exDate": "2026-12-01T03:00:00.000Z",
                "rate": 0.42,
            }],
            "stockDividends": [{
                "label": "BONIFICACAO",
                "approvedOn": "2026-10-01T03:00:00.000Z",
                "factor": 1.05,
                "completeFactor": "1,05 para 1",
            }],
        })
        self.assertEqual(len(normalized), 2)
        cash = next(item for item in normalized if item["type"] == "JCP")
        self.assertEqual(cash["value"], 0.42)
        self.assertEqual(cash["record_date"], "2026-11-30")
        stock = next(item for item in normalized if item["type"] == "BONIFICACAO")
        self.assertEqual(stock["value"], 1.05)
        self.assertIn("1,05", stock["remarks"])

    def test_payload_normalizes_legacy_brapi_response(self):
        normalized = normalize_stock_payload({
            "results": [{
                "symbol": "PETR4",
                "regularMarketPrice": 38.12,
                "summaryProfile": {"sector": "Energia"},
                "defaultKeyStatistics": {"priceEarnings": {"raw": 5.2}},
                "financialData": {"returnOnEquity": {"raw": 0.2}},
                "historicalDataPrice": [{"date": 1793404800, "close": 38, "adjustedClose": 37.9}],
                "dividendsData": {"cashDividends": [{"label": "DIVIDENDO", "rate": 1.1}]},
            }]
        })
        self.assertEqual(normalized["symbol"], "PETR4")
        self.assertEqual(normalized["quote"]["regularMarketPrice"], 38.12)
        self.assertEqual(normalized["profile"]["sector"], "Energia")
        self.assertEqual(normalized["statistics"]["priceEarnings"]["raw"], 5.2)
        self.assertEqual(normalized["financial"]["returnOnEquity"]["raw"], 0.2)
        self.assertEqual(len(normalized["history"]), 1)
        self.assertEqual(len(normalized["dividends"]), 1)

    def test_payload_accepts_v2_data_wrapper(self):
        normalized = normalize_stock_payload({
            "results": [{
                "requestedSymbol": "VALE3",
                "symbol": "VALE3",
                "data": {
                    "regularMarketPrice": 60.0,
                    "historicalDataPrice": [{"date": "2026-11-20", "close": 59.5}],
                    "dividendsData": {"cashDividends": []},
                },
            }]
        })
        self.assertEqual(normalized["symbol"], "VALE3")
        self.assertEqual(normalized["quote"]["regularMarketPrice"], 60.0)
        self.assertEqual(normalized["history"][0]["date"], "2026-11-20")

    def test_finite_number_accepts_raw_and_localized_formatted_values(self):
        self.assertEqual(finite_number({"raw": 1234.56, "fmt": "R$ 1.234,56"}), 1234.56)
        self.assertEqual(finite_number({"fmt": "R$ 1.234,56"}), 1234.56)
        self.assertEqual(finite_number("1,234.56"), 1234.56)
        self.assertIsNone(finite_number("—"))
        self.assertIsNone(finite_number(None))

    def test_payload_accepts_top_level_data_list_without_duplicating_series(self):
        normalized = normalize_stock_payload({
            "data": [{
                "symbol": "ITUB4",
                "regularMarketPrice": 30.5,
                "historicalDataPrice": [{"date": "2026-11-20", "close": 30.0}],
                "dividendsData": {"cashDividends": []},
            }]
        })
        self.assertEqual(normalized["symbol"], "ITUB4")
        self.assertEqual(normalized["quote"]["regularMarketPrice"], 30.5)
        self.assertNotIn("historicalDataPrice", normalized["quote"])
        self.assertNotIn("dividendsData", normalized["quote"])
        self.assertEqual(len(normalized["history"]), 1)

    def test_timestamp_normalization_accepts_seconds_and_iso(self):
        self.assertEqual(normalize_stock_date("2026-11-28T03:00:00.000Z"), "2026-11-28")
        self.assertEqual(normalize_stock_date("2026-11-28"), "2026-11-28")
        self.assertTrue(normalize_stock_date(1793404800).startswith("2026-"))

    def test_invalid_or_empty_payload_is_safe(self):
        normalized = normalize_stock_payload({})
        self.assertEqual(normalized["symbol"], "")
        self.assertEqual(normalized["history"], [])
        self.assertEqual(normalized["dividends"], [])


if __name__ == "__main__":
    unittest.main()
