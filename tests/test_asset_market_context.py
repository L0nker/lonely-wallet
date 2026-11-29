import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")


class AssetMarketContextRegressionTests(unittest.TestCase):
    def test_brapi_headers_are_resolved_before_parallel_workers(self):
        start = MAIN.index("def _brapi_v2_stock_modules(")
        end = MAIN.index("\ndef _yahoo_quote_summary(", start)
        block = MAIN[start:end]
        self.assertLess(block.index("headers = _variable_brapi_headers()"), block.index("def fetch(item):"))
        fetch_block = block[block.index("def fetch(item):"):]
        self.assertNotIn("_variable_brapi_headers()", fetch_block)
        self.assertIn("_map_with_wallet_context(executor, fetch, specifications.items())", block)

    def test_market_worker_context_is_propagated_without_flask_g(self):
        self.assertIn("def _invoke_with_wallet_context(wallet_context, function, args, kwargs):", MAIN)
        helper = MAIN[MAIN.index("def _invoke_with_wallet_context("):MAIN.index("def active_db_path(")]
        self.assertIn("ACTIVE_WALLET_CONTEXT.set(wallet_context)", helper)
        self.assertIn("Flask request/application contexts and ``g`` are intentionally not copied", helper)
        self.assertIn("def _submit_with_wallet_context(", helper)
        self.assertIn("def _map_with_wallet_context(", helper)
        for name, next_name in (("def _fii_detail(", "def _merge_missing_market_fields("),
                                ("def _stock_market_detail(", "def _yahoo_market_detail(")):
            start = MAIN.index(name)
            end = MAIN.index(next_name, start)
            block = MAIN[start:end]
            if "ThreadPoolExecutor" in block:
                self.assertTrue("_submit_with_wallet_context" in block or "_map_with_wallet_context" in block)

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
