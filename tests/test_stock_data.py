import unittest

from app.stock_data import (
    finite_number,
    normalize_stock_date,
    normalize_stock_timestamp,
    normalize_stock_dividends,
    normalize_stock_history,
    normalize_stock_payload,
    normalize_fii_indicators,
    normalize_fii_properties,
    normalize_fii_reports,
    normalize_fii_dividends,
    normalize_fii_portfolio,
    normalize_fii_history,
    normalize_fii_list,
    normalize_fii_records,
    normalize_yahoo_chart,
    normalize_crypto_payload,
    calculate_bazin,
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
        self.assertEqual(normalized[0]["raw_close"], 43.0)
        self.assertEqual(normalized[0]["adjusted_close"], 44.0)
        self.assertTrue(normalized[0]["adjusted_close_available"])
        self.assertFalse(normalized[-1]["adjusted_close_available"])
        self.assertEqual(normalized[-1]["close"], 42.0)
        self.assertEqual(normalized[-1]["raw_close"], 42.0)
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


    def test_finite_number_preserves_scientific_notation(self):
        self.assertEqual(finite_number("1e3"), 1000.0)
        self.assertEqual(finite_number("1.25e-3"), 0.00125)
        self.assertEqual(finite_number("1,25e-3"), 0.00125)
        self.assertEqual(finite_number("-2.5E+4"), -25000.0)
        self.assertEqual(finite_number("1.234,5e2"), 123450.0)
        self.assertEqual(finite_number("R$ 1e3"), 1000.0)
        self.assertEqual(finite_number("R$ 1,25e-3"), 0.00125)
        self.assertEqual(finite_number("1.25e-3 BRL"), 0.00125)
        self.assertEqual(finite_number({"fmt": "US$ 2.5E+4"}), 25000.0)
        self.assertEqual(finite_number("EUR 1.234,56"), 1234.56)
        self.assertIsNone(finite_number("1e999"))
        self.assertIsNone(finite_number("1e"))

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


    def test_quote_timestamp_keeps_intraday_time_while_candle_dates_remain_date_only(self):
        value = normalize_stock_timestamp(1793404800)
        self.assertRegex(value, r"^2026-\d{2}-\d{2}T")
        self.assertTrue(normalize_stock_timestamp("2026-11-28").startswith("2026-11-28"))
        self.assertIn("T12:34:56", normalize_stock_timestamp("2026-11-28T12:34:56Z"))

    def test_invalid_or_empty_payload_is_safe(self):
        normalized = normalize_stock_payload({})
        self.assertEqual(normalized["symbol"], "")
        self.assertEqual(normalized["history"], [])
        self.assertEqual(normalized["dividends"], [])

    def test_crypto_history_accepts_price_value_and_timestamp_aliases(self):
        normalized = normalize_crypto_payload({"coins": [{
            "coin": "BTC", "price": 350000.0, "currency": "BRL",
            "historicalDataPrice": [
                {"timestamp": 1793404800, "price": 345000.0, "totalVolume": 1200},
                {"datetime": "2026-11-28T00:00:00Z", "value": 350000.0, "volume": 1500},
            ],
        }]}, "BTC")
        self.assertEqual(normalized["symbol"], "BTC")
        self.assertEqual(len(normalized["history"]), 2)
        self.assertEqual(normalized["history"][0]["close"], 345000.0)
        self.assertEqual(normalized["history"][0]["volume"], 1200.0)
        self.assertEqual(normalized["history"][1]["close"], 350000.0)


    def test_fii_indicators_merge_wrapped_data_and_do_not_leak_other_symbols(self):
        payload = {"data": {"symbol": "HGLG11", "indicators": {
            "price": 146.70, "priceToNav": 0.89, "dividendYield12m": 0.0921,
            "navPerShare": 165.02, "totalInvestors": 633787,
        }}}
        normalized = normalize_fii_indicators(payload, "HGLG11")
        self.assertEqual(normalized["symbol"], "HGLG11")
        self.assertEqual(normalized["priceToNav"], 0.89)
        self.assertEqual(normalize_fii_indicators(payload, "MXRF11"), {})

    def test_fii_list_normalizes_key_market_indicators(self):
        rows = normalize_fii_list({"fiis": [{
            "symbol": "HGLG11", "name": "Patria Log", "price": 146.7,
            "priceToNav": 0.89, "dividendYield12m": 0.0921,
            "navPerShare": 165.02, "totalInvestors": 633787,
            "segmentType": "Logística", "administratorName": "Administrador",
        }]})
        self.assertEqual(rows[0]["ticker"], "HGLG11")
        self.assertEqual(rows[0]["preco"], 146.7)
        self.assertEqual(rows[0]["pvp"], 0.89)
        self.assertEqual(rows[0]["cotistas"], 633787.0)
        self.assertEqual(rows[0]["segmento"], "Logística")

    def test_fii_properties_keep_summary_and_nested_property_rows(self):
        payload = {"data": {"symbol": "HGLG11", "referenceDate": "2026-09-30",
            "summary": {"count": 25, "totalArea": 1500000, "vacancyRate": 0.0328},
            "properties": [{"name": "Galpão A", "area": 100000, "vacancyRate": 0.02}]}}
        result = normalize_fii_properties(payload, "HGLG11")
        self.assertEqual(result["referenceDate"], "2026-09-30")
        self.assertEqual(result["summary"]["vacancyRate"], 0.0328)
        self.assertEqual(result["properties"][0]["name"], "Galpão A")
        self.assertEqual(normalize_fii_properties(payload, "MXRF11")["properties"], [])

    def test_fii_reports_unwrap_symbol_scoped_response(self):
        payload = {"data": {"symbol": "HGLG11", "reports": [
            {"symbol": "HGLG11", "referenceDate": "2026-09-30", "equity": 7000000000, "sharesOutstanding": 46398492},
            {"symbol": "HGLG11", "referenceDate": "2026-08-31", "equity": 6900000000},
        ]}}
        rows = normalize_fii_reports(payload, "HGLG11")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["referenceDate"], "2026-09-30")
        self.assertEqual(normalize_fii_reports(payload, "MXRF11"), [])

    def test_fii_dividends_keep_raw_cash_rate_and_isin_code(self):
        rows = normalize_fii_dividends({"dividends": [
            {"symbol": "HGLG11", "label": "RENDIMENTO", "rate": 1.10, "rawRate": 1.08,
             "lastDatePrior": "2026-10-31", "paymentDate": "2026-11-14", "isinCode": "BRHGLGCTF005"},
            {"symbol": "HGLG11", "label": "AMORTIZAÇÃO", "rate": 0.30, "rawRate": 0.30,
             "paymentDate": "2026-10-10"},
        ]}, "HGLG11")
        # Eventos ordenados por data de pagamento decrescente.
        self.assertEqual(rows[0]["type"], "RENDIMENTO")
        self.assertEqual(rows[0]["value"], 1.08)
        amortization = next(row for row in rows if row["type"] == "AMORTIZAÇÃO")
        self.assertEqual(amortization["value"], 0.30)
        rend = next(row for row in rows if row["type"] == "RENDIMENTO")
        self.assertEqual(rend["value"], 1.08)
        self.assertEqual(rend["adjusted_value"], 1.10)
        self.assertEqual(rend["isin"], "BRHGLGCTF005")

    def test_fii_portfolio_normalizes_allocations_and_never_uses_another_ticker(self):
        payload = {"fiis": [
            {"symbol": "MXRF11", "allocations": [{"assetClass": "cri", "value": 500, "percentage": 50}]},
            {"symbol": "HGLG11", "referenceDate": "2026-09-30",
             "allocations": [{"assetClass": "real_estate", "count": 25, "value": 900, "percentage": 80}],
             "properties": [{"name": "Galpão A", "area": 100000}],
             "financialAssets": [{"name": "Caixa", "value": 100}],
             "fundHoldings": [{"name": "Outro FII", "ticker": "XPTO11", "value": 50}]}
        ]}
        portfolio = normalize_fii_portfolio(payload, "HGLG11")
        self.assertEqual(portfolio["referenceDate"], "2026-09-30")
        self.assertEqual(portfolio["positions"][0]["name"], "Imóveis")
        self.assertEqual(len(portfolio["properties"]), 1)
        wrong = normalize_fii_portfolio(payload, "VISC11")
        self.assertEqual(wrong["positions"], [])

    def test_fii_history_exact_ticker_and_flat_single_symbol_history(self):
        payload = {"fiis": [{"symbol": "HGLG11", "historicalDataPrice": [
            {"date": "2026-11-20", "close": 146.2}, {"date": "2026-11-21", "close": 146.7}
        ]}]}
        self.assertEqual(len(normalize_fii_history(payload, "HGLG11")), 2)
        self.assertEqual(normalize_fii_history(payload, "MXRF11"), [])

    def test_yahoo_chart_normalizes_cash_dividend_events(self):
        payload = {"chart": {"result": [{
            "meta": {"symbol": "HGLG11.SA", "currency": "BRL", "regularMarketPrice": 147.2},
            "timestamp": [1794009600],
            "indicators": {"quote": [{"close": [146.0]}], "adjclose": [{"adjclose": [147.2]}]},
            "events": {"dividends": {"1794009600": {"date": 1794009600, "amount": 1.10}}}
        }]}}
        normalized = normalize_yahoo_chart(payload, "HGLG11.SA")
        self.assertEqual(normalized["quote"]["regularMarketPrice"], 147.2)
        self.assertEqual(normalized["history"][0]["close"], 147.2)
        self.assertEqual(normalized["history"][0]["raw_close"], 146.0)
        self.assertEqual(len(normalized["dividends"]), 1)
        self.assertEqual(normalized["dividends"][0]["value"], 1.10)
        self.assertEqual(normalized["dividends"][0]["type"], "Rendimento")


    def test_stock_payload_preserves_complete_provider_response_for_raw_view(self):
        payload = {"results": [{
            "symbol": "PETR4", "regularMarketPrice": 38.12,
            "summaryProfile": {"sector": "Energia", "customProviderField": "preserved"},
            "defaultKeyStatistics": {"priceEarnings": {"raw": 5.2}},
            "financialData": {"returnOnEquity": {"raw": 0.2}},
            "providerSpecificNestedField": {"newField": [1, 2, 3]},
            "historicalDataPrice": [{"date": "2026-11-27", "close": 38.0}],
        }], "requestedAt": "2026-11-28T12:00:00Z", "took": 11}
        normalized = normalize_stock_payload(payload)
        raw = normalized["raw"]["provider_payload"]
        self.assertEqual(raw["results"][0]["providerSpecificNestedField"]["newField"], [1, 2, 3])
        self.assertEqual(raw["requestedAt"], "2026-11-28T12:00:00Z")
        self.assertEqual(normalized["raw"]["profile"]["customProviderField"], "preserved")

    def test_fii_generic_records_preserve_all_fields_and_filter_requested_ticker(self):
        payload = {"history": [
            {"symbol": "HGLG11", "referenceDate": "2026-09-01", "priceToNav": 0.89,
             "additionalField": {"nestedMetric": 123, "sourceLabel": "CVM"}},
            {"symbol": "MXRF11", "referenceDate": "2026-09-01", "priceToNav": 1.01},
        ]}
        rows = normalize_fii_records(payload, "HGLG11", "history", "data", "items")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["additionalField"]["nestedMetric"], 123)
        self.assertEqual(rows[0]["additionalField"]["sourceLabel"], "CVM")

    def test_fii_dividends_are_not_truncated_by_ui_or_normalizer_caps(self):
        payload = {"dividends": [
            {"symbol": "HGLG11", "label": "RENDIMENTO", "rate": 0.1,
             "paymentDate": f"2026-{(idx % 12) + 1:02d}-15", "reference": idx}
            for idx in range(260)
        ]}
        rows = normalize_fii_dividends(payload, "HGLG11")
        self.assertEqual(len(rows), 260)
        self.assertEqual(len({row["raw"]["reference"] for row in rows}), 260)

    def test_bazin_uses_five_completed_calendar_years_and_excludes_amortization(self):
        events = [
            {"type": "DIVIDENDO", "date": "2021-12-15", "value": 1.0},
            {"type": "JCP", "date": "2022-06-15", "value": 2.0},
            {"type": "DIVIDENDO", "date": "2023-06-15", "value": 3.0},
            {"type": "AMORTIZAÇÃO", "date": "2023-07-15", "value": 90.0},
            {"type": "DIVIDENDO", "date": "2024-06-15", "value": 4.0},
            {"type": "JCP", "date": "2025-06-15", "value": 5.0},
        ]
        result = calculate_bazin(events, 6, "2026-06-01")
        self.assertEqual(list(result["years"].keys()), ["2021", "2022", "2023", "2024", "2025"])
        self.assertEqual(result["average_annual_dividend"], 3.0)
        self.assertEqual(result["price_ceiling"], 50.0)
        self.assertEqual(result["event_count"], 5)
        self.assertTrue(result["coverage_complete"])

    def test_bazin_partial_coverage_is_marked(self):
        result = calculate_bazin([{"type": "DIVIDENDO", "date": "2025-06-01", "value": 2.0}], 6, "2026-06-01")
        self.assertFalse(result["coverage_complete"])
        self.assertEqual(result["years_observed"], 1)
        self.assertIn("Cobertura parcial", result["note"])


    def test_yahoo_chart_ignores_malformed_result_and_indicator_shapes(self):
        malformed_payloads = [
            {"chart": {"result": 7}},
            {"chart": {"result": {"meta": {"symbol": "PETR4"}}}},
            {"chart": {"result": [{"timestamp": [1794009600], "indicators": {"quote": {"close": [10]}}}]}},
            {"chart": {"result": [{"timestamp": [1794009600], "indicators": {"quote": [{"close": {"0": 10}}]}}]}},
            {"chart": {"result": [{"timestamp": [1794009600], "indicators": {"quote": [{"close": [10]}], "adjclose": {"adjclose": [11]}}}]}},
        ]
        for payload in malformed_payloads:
            with self.subTest(payload=payload):
                normalized = normalize_yahoo_chart(payload, "PETR4")
                self.assertIsInstance(normalized, dict)
                self.assertIsInstance(normalized["history"], list)

    def test_yahoo_chart_skips_invalid_dates_and_keeps_valid_rows(self):
        normalized = normalize_yahoo_chart({
            "chart": {"result": [{
                "meta": {"symbol": "PETR4"},
                "timestamp": ["not-a-date", 1794009600],
                "indicators": {"quote": [{"close": [10, 11]}]},
            }]}
        }, "PETR4")
        self.assertEqual(len(normalized["history"]), 1)
        self.assertGreater(normalized["history"][0]["close"], 0)


    def test_fii_reports_ignore_non_object_rows_without_raising(self):
        self.assertEqual(normalize_fii_reports({"reports": [None, "invalid", 7]}, "HGLG11"), [])
        self.assertEqual(normalize_fii_reports({"reports": [{"reports": [None, 7]}]}, "HGLG11"), [])


    def test_bazin_ignores_cash_events_without_explicit_dividend_or_jcp_type(self):
        events = [
            {"type": "DIVIDENDO", "date": "2025-06-15", "value": 1.0},
            {"date": "2025-07-15", "value": 90.0},
            {"type": "", "date": "2025-08-15", "value": 80.0},
            {"type": "TAXA ADMINISTRATIVA", "date": "2025-09-15", "value": 70.0},
        ]
        result = calculate_bazin(events, 6, "2026-06-01")
        self.assertEqual(result["event_count"], 1)
        self.assertEqual(result["years"]["2025"], 1.0)
        self.assertEqual(result["average_annual_dividend"], 0.2)
        self.assertEqual(result["price_ceiling"], 3.33)


    def test_bazin_ignores_generic_provento_fallback_from_unclassified_cash_event(self):
        events = normalize_stock_dividends({
            "cashDividends": [
                {"paymentDate": "2025-06-15", "rate": 90.0},
                {"label": "DIVIDENDO", "paymentDate": "2025-07-15", "rate": 1.0},
            ]
        })

        # Rows without label/type receive the display fallback "Provento".
        # That generic fallback must not be treated as an explicit income type.
        generic = next(event for event in events if event["type"] == "Provento")
        self.assertEqual(generic["value"], 90.0)

        result = calculate_bazin(events, 6, "2026-06-01")
        self.assertEqual(result["event_count"], 1)
        self.assertEqual(result["years"]["2025"], 1.0)
        self.assertEqual(result["average_annual_dividend"], 0.2)


if __name__ == "__main__":
    unittest.main()
