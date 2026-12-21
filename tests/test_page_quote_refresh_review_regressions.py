"""Regression tests: page navigation only reads SQLite quote snapshots."""
from pathlib import Path
import ast
ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def _function_source(name):
    node = next(item for item in TREE.body if isinstance(item, ast.FunctionDef) and item.name == name)
    return ast.get_source_segment(MAIN, node)


def test_dashboard_uses_only_cached_quotes_and_never_selects_a_page_provider():
    source = _function_source("dashboard")
    assert "_quote_page_refresh_due" not in source
    assert "_quote_source_for_page_reload" not in source
    assert "force_refresh_quotes=True" not in source
    assert "carteira(use_cached_market_quotes=True)" in source
    assert "carteira(use_cached_quotes=True)" not in source


def test_dashboard_lock_is_not_based_on_quote_cache_expiration():
    source = _function_source("_serialize_dashboard_full_refresh")
    assert "_quote_page_refresh_due" not in source
    assert "should_lock = not cached_snapshot" in source


def test_quote_tooltip_hides_yfinance_implementation_suffix_from_api_name():
    hint = HTML[HTML.index("function quoteTooltipHint("):HTML.index("function variationMoneyHint")]
    assert "'yahoo finance (yfinance)':'Yahoo Finance'" in hint

def test_quote_tooltip_shows_only_date_and_minute_in_sao_paulo():
    hint = HTML[HTML.index("function quoteUpdatedHint("):HTML.index("function variationMoneyHint")]
    assert "function quoteUpdatedHint(fetchedAt)" in hint
    assert "timeZone:'America/Sao_Paulo'" in hint
    assert "hour:'2-digit',minute:'2-digit'" in hint
    assert "second:" not in hint
    assert "apiName" not in hint
    assert "quoteTooltipHint(i)" in HTML
