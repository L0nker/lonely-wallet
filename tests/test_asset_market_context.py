import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


class AssetMarketContextRegressionTests(unittest.TestCase):
    def test_brapi_headers_are_resolved_before_sequential_module_requests(self):
        start = MAIN.index("def _brapi_v2_stock_modules(")
        end = MAIN.index("\ndef _yahoo_quote_summary(", start)
        block = MAIN[start:end]
        self.assertLess(block.index("headers = _variable_brapi_headers()"), block.index("def fetch(item):"))
        fetch_block = block[block.index("def fetch(item):"):]
        self.assertNotIn("_variable_brapi_headers()", fetch_block)
        self.assertIn("for item in specifications.items():", block)
        self.assertIn("fetch(item)", block)
        self.assertNotIn("ThreadPoolExecutor", block)

    def test_only_quote_fallback_uses_a_bounded_worker_pool(self):
        self.assertIn("ThreadPoolExecutor", MAIN)
        self.assertIn("QUOTE_FALLBACK_MAX_WORKERS", MAIN)
        self.assertNotIn("as_completed", MAIN)
        self.assertNotIn("_map_with_wallet_context", MAIN)
        self.assertNotIn("_submit_with_wallet_context", MAIN)
        self.assertIn("with EXTERNAL_HTTP_REQUEST_LOCK:", MAIN)
        for name, next_name in (("def _fii_detail(", "def _merge_missing_market_fields("),
                                ("def _stock_market_detail(", "def _yahoo_market_detail(")):
            start = MAIN.index(name)
            end = MAIN.index(next_name, start)
            block = MAIN[start:end]
            self.assertNotIn("ThreadPoolExecutor", block)
            self.assertNotIn("as_completed", block)


    def test_stock_date_normalizer_is_imported_for_fii_reference_dates(self):
        imports = MAIN[:MAIN.index("app = Flask(")]
        self.assertIn("normalize_stock_date", imports)
        self.assertIn('normalize_stock_date(properties.get("referenceDate"))', MAIN)

    def test_coingecko_is_registered_and_uses_demo_header(self):
        self.assertIn("'coingecko': {'name':'CoinGecko'", MAIN)
        self.assertIn("'x-cg-demo-api-key'", MAIN)
        self.assertIn("https://api.coingecko.com/api/v3/coins/markets", MAIN)
        self.assertIn("https://api.coingecko.com/api/v3/coins/", MAIN)
        self.assertIn("/market_chart'", MAIN)
        self.assertIn("history_range_limited = period in ('2y', '5y', '10y', 'max')", MAIN)


if __name__ == "__main__":
    unittest.main()
