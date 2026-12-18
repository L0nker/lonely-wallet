"""Regression coverage for the page-triggered quote refresh review findings."""
import ast
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")
DOCKERFILE = (ROOT / "Dockerfile").read_text(encoding="utf-8")
TREE = ast.parse(MAIN)


def _function_source(name):
    node = next(
        item for item in TREE.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name
    )
    return ast.get_source_segment(MAIN, node)


def _page_quote_selector(assets, rotation, cooldowns=None, intervals=None):
    source = _function_source("_quote_source_for_page_reload")
    scope = {
        "time": time,
        "_quote_rotation_providers": lambda: ["yahoo", "brapi", "hgbrasil"],
        "_quote_worker_portfolio_assets": lambda: assets,
        "_quote_worker_asset_market": lambda asset: asset["market"],
        "_wallet_snapshot_get": lambda key: rotation,
        "_provider_cooldown_remaining": lambda provider, now=None: (cooldowns or {}).get(provider, 0),
        "_quote_rotation_source_min_interval_seconds": lambda provider: (intervals or {}).get(provider, 1800),
        "QUOTE_PAGE_CACHE_TTL_SECONDS": 600,
    }
    exec(compile(source, str(ROOT / "app" / "main.py"), "exec"), scope)
    return scope["_quote_source_for_page_reload"]


def test_page_quote_selector_respects_each_provider_minimum_revisit_window():
    now = 1_000_000
    rotation = {
        "payload": {
            "next_provider_index": 0,
            "provider_last_run_at": {
                "yahoo": now - 600,
                "brapi": now - 1800,
                "hgbrasil": now - 300,
            },
        }
    }
    select = _page_quote_selector(
        [{"market": "b3"}],
        rotation,
        intervals={"yahoo": 1800, "brapi": 1800, "hgbrasil": 1800},
    )
    assert select(now=now) == ("brapi", 2, ["yahoo", "brapi", "hgbrasil"])


def test_page_refresh_falls_back_to_yahoo_after_ten_minutes_when_all_sources_wait(monkeypatch):
    now = 1_000_000
    rotation = {
        "payload": {
            "next_provider_index": 0,
            "provider_last_run_at": {
                "yahoo": now - 28 * 60,
                "brapi": now - 25 * 60,
                "hgbrasil": now - 29 * 60,
            },
        }
    }
    select = _page_quote_selector(
        [{"market": "b3"}],
        rotation,
        intervals={"yahoo": 1800, "brapi": 1800, "hgbrasil": 1800},
    )
    assert select(now=now) == ("yahoo", 1, ["yahoo", "brapi", "hgbrasil"])

    # A real provider cooldown still blocks the retry.
    select_with_cooldown = _page_quote_selector(
        [{"market": "b3"}],
        rotation,
        cooldowns={"yahoo": 120},
        intervals={"yahoo": 1800, "brapi": 1800, "hgbrasil": 1800},
    )
    assert select_with_cooldown(now=now) == (None, 0, ["yahoo", "brapi", "hgbrasil"])


def test_page_quote_selector_can_skip_failed_provider_for_one_sequential_advance():
    now = 1_000_000
    rotation = {"payload": {"next_provider_index": 0, "provider_last_run_at": {}}}
    select = _page_quote_selector([{"market": "b3"}], rotation)
    assert select(now=now, exclude_providers={"yahoo"}) == (
        "brapi", 2, ["yahoo", "brapi", "hgbrasil"]
    )


def test_page_quote_success_count_requires_a_new_fresh_dated_response():
    source = _function_source("_page_quote_source_success_count")
    candidates = {
        "FRESH3": {
            "regularMarketPrice": 12.0,
            "quoteLastUpdated": "2026-12-18T12:30:00-03:00",
            "quoteFetchedAt": 1_800_000_000,
        },
        "STALE3": {
            "regularMarketPrice": 11.0,
            "quoteLastUpdated": "2026-12-18T11:49:00-03:00",
            "quoteFetchedAt": 1_799_999_900,
        },
        "OLD3": {
            "regularMarketPrice": 10.0,
            "quoteLastUpdated": "2026-12-18T12:29:00-03:00",
            "quoteFetchedAt": 1_799_999_999,
        },
    }
    scope = {
        "_load_market_quote_candidate": lambda ticker, provider: candidates.get(ticker, {}),
        "_first_positive_price": lambda *values: next((float(v) for v in values if v), 0.0),
        "_quote_timestamp_epoch": lambda item: 1_800_000_000 if item.get("quoteLastUpdated") else None,
        "_cache_epoch": lambda value: float(value or 0),
    }
    exec(compile(source, str(ROOT / "app" / "main.py"), "exec"), scope)
    assert scope["_page_quote_source_success_count"](
        [{"ticker": "FRESH3"}, {"ticker": "STALE3"}, {"ticker": "OLD3"}],
        "yahoo",
        1_800_000_000,
    ) == 1


def test_dashboard_page_refresh_advances_once_when_selected_source_returns_no_fresh_prices():
    dashboard = _function_source("dashboard")
    assert "if source_success == 0:" in dashboard
    assert "_quote_source_for_page_reload(\n                    exclude_providers={quote_source}" in dashboard
    assert "carteira(\n                        force_refresh_quotes=True,\n                        quote_source=fallback_source," in dashboard
    assert "'immediate_advance_used': len(quote_attempts) > 1" in dashboard
    assert "Nenhum segundo avanço será feito neste carregamento." in dashboard


def test_page_quote_selector_never_sends_usd_portfolios_to_b3_only_sources():
    now = 1_000_000
    rotation = {
        "payload": {
            "next_provider_index": 0,
            "provider_last_run_at": {"yahoo": now - 1800},
        }
    }
    select = _page_quote_selector([{"market": "usd"}], rotation)
    assert select(now=now) == ("yahoo", 0, ["yahoo"])


def test_mixed_b3_and_usd_portfolios_use_yahoo_as_the_shared_eligible_source():
    now = 1_000_000
    rotation = {"payload": {"next_provider_index": 1, "provider_last_run_at": {}}}
    select = _page_quote_selector(
        [{"market": "b3"}, {"market": "usd"}],
        rotation,
    )
    assert select(now=now) == ("yahoo", 0, ["yahoo"])


def test_page_refresh_persists_last_attempt_per_provider_even_after_failed_source_turn():
    dashboard = _function_source("dashboard")
    assert "provider_last_run_at = dict(previous_payload.get('provider_last_run_at') or {})" in dashboard
    assert "provider_last_run_at[attempted['provider']] = attempted['started_epoch']" in dashboard
    assert "provider_last_run_at[quote_source] = time.time()" not in dashboard
    assert "'provider_last_run_at': provider_last_run_at" in dashboard


def test_scheduled_quote_worker_is_not_started_in_page_triggered_mode():
    assert "\n_start_quote_worker()\n" not in MAIN
    assert "LONELY_WALLET_ENABLE_QUOTE_WORKER=0" in DOCKERFILE


def test_synchronous_dashboard_request_timeout_is_aligned_with_gunicorn_limit():
    assert "timeoutMs:1100000" in HTML
    assert "timeoutMs:90000" not in HTML
    assert '"--timeout", "1200"' in DOCKERFILE
