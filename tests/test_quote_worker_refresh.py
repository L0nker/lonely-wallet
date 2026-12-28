"""Regression tests for Yahoo-first quote refresh, fallbacks and telemetry."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import types
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

_TEST_DATA = Path(tempfile.mkdtemp(prefix="lonely-wallet-quote-refresh-tests-"))
os.environ.setdefault("ASSETS_DB_PATH", str(_TEST_DATA / "ativos.db"))
os.environ.setdefault("DB_PATH", str(_TEST_DATA / "legacy.db"))
os.environ.setdefault("TOKEN_DB_PATH", str(_TEST_DATA / "tokens.db"))
os.environ.setdefault("DATA_DIR", str(_TEST_DATA / "data"))
os.environ.setdefault("SESSION_SECRET_FILE", str(_TEST_DATA / ".session.key"))
os.environ.setdefault("API_KEYS_KEY_FILE", str(_TEST_DATA / ".api.key"))

from app import main as wallet
from app.quote_engine import QuoteCandidate, store_quote_cycle_metrics

TZ = ZoneInfo("America/Sao_Paulo")


def _candidate(ticker, price=10.0, source="Yahoo Finance (yfinance)"):
    now = datetime.now(TZ).replace(microsecond=0)
    return wallet.make_quote_candidate(
        ticker, price, "BRL", source, now, now, now=now
    )


def _fake_quote_worker_common(monkeypatch, assets):
    monkeypatch.setattr(wallet, "BACKGROUND_CACHE_REFRESH_STARTED_AT", 0)
    monkeypatch.setattr(wallet, "BACKGROUND_CACHE_REFRESH_STARTUP_GRACE_SECONDS", 0)
    monkeypatch.setattr(wallet, "_quote_worker_portfolio_assets", lambda: assets)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: None)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {})
    monkeypatch.setattr(wallet, "_record_quote_cycle_metrics", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        wallet, "DASHBOARD_FULL_REFRESH_LOCK",
        types.SimpleNamespace(locked=lambda: True),
    )


def test_yfinance_uses_one_batch_with_configurable_five_thread_cap(monkeypatch):
    now = datetime.now(TZ).replace(microsecond=0)
    symbols = [f"ACAO{i:02d}.SA" for i in range(25)]
    columns = pd.MultiIndex.from_tuples([("Close", symbol) for symbol in symbols])
    frame = pd.DataFrame([[10.0] * len(symbols)], index=[now], columns=columns)
    calls = []

    def fake_download(**kwargs):
        calls.append(kwargs)
        return frame

    fake = types.ModuleType("yfinance")
    fake.download = fake_download
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "YFINANCE_DOWNLOAD_THREADS", 5)

    assets = [
        {"ticker": f"ACAO{i:02d}", "tipo": "acao", "currency": "BRL"}
        for i in range(25)
    ]
    result = wallet._quote_worker_download_yahoo_batch(assets)

    assert len(calls) == 1
    assert len(calls[0]["tickers"]) == 25
    assert calls[0]["threads"] == 5
    assert set(result) == {f"ACAO{i:02d}" for i in range(25)}


def test_yahoo_429_persists_cooldown_and_skips_the_next_batch(monkeypatch):
    state = {"cooldown": 0, "download_calls": 0, "saved": []}

    class YFRateLimitError(Exception):
        pass

    def fake_download(**kwargs):
        state["download_calls"] += 1
        raise YFRateLimitError("Too Many Requests: HTTP 429 rate limited")

    fake = types.ModuleType("yfinance")
    fake.download = fake_download
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: state["cooldown"])
    monkeypatch.setattr(
        wallet, "_provider_set_cooldown",
        lambda provider, seconds, status, reason: (
            state.update(cooldown=seconds),
            state["saved"].append((provider, seconds, status, reason)),
        ),
    )
    assets = [{"ticker": "PETR4", "tipo": "acao", "currency": "BRL"}]

    assert wallet._quote_worker_download_yahoo_batch(assets) == {}
    assert state["saved"] and state["saved"][0][0] == "yahoo"
    assert state["saved"][0][2] == 429
    assert state["download_calls"] == 1
    assert wallet._quote_worker_download_yahoo_batch(assets) == {}
    assert state["download_calls"] == 1


def test_quote_worker_rejects_direct_candidate_with_future_timestamp_before_any_cache_write(monkeypatch):
    now = datetime.now(TZ).replace(microsecond=0)
    future = now + timedelta(days=45)
    writes = []
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {})
    monkeypatch.setattr(
        wallet, "_store_market_quote_candidate",
        lambda *args: writes.append(("canonical", args)),
    )
    monkeypatch.setattr(
        wallet, "_save_last_valid_quote",
        lambda *args: writes.append(("snapshot", args)),
    )
    monkeypatch.setattr(wallet, "CACHE", {})

    # Construção direta ignora make_quote_candidate(), portanto o worker
    # precisa repetir a validação de timestamp antes de qualquer persistência.
    candidate = QuoteCandidate(
        ticker="FUTR3", price=99.0, currency="BRL",
        source="Yahoo Finance", quoted_at=future.isoformat(),
        fetched_at=now.isoformat(), status="fresh",
    )
    assert wallet._quote_worker_store_candidate(candidate, "yahoo") is False
    assert writes == []
    assert "FUTR3" not in wallet.CACHE


def test_quote_worker_replaces_an_implausibly_future_canonical_timestamp(monkeypatch):
    now = datetime.now(TZ).replace(microsecond=0)
    future = now + timedelta(days=45)
    stored = []
    monkeypatch.setattr(
        wallet,
        "_load_canonical_quote",
        lambda ticker: {
            "regularMarketPrice": 999.0,
            "quoteLastUpdated": future.isoformat(),
            "quoteProvider": "legacy cache",
        },
    )
    monkeypatch.setattr(
        wallet,
        "_store_market_quote_candidate",
        lambda ticker, provider, payload: stored.append((ticker, provider, dict(payload))) or True,
    )
    monkeypatch.setattr(wallet, "_save_last_valid_quote", lambda *_args: None)
    monkeypatch.setattr(wallet, "CACHE", {})

    candidate = wallet.make_quote_candidate(
        "PETR4", 42.0, "BRL", "Yahoo Finance",
        now - timedelta(minutes=1), now, now=now,
    )
    assert candidate is not None
    assert wallet._quote_worker_store_candidate(candidate, "yahoo") is True
    assert len(stored) == 1
    assert stored[0][0:2] == ("PETR4", "yahoo")
    assert stored[0][2]["regularMarketPrice"] == 42.0
    assert stored[0][2]["quoteLastUpdated"] == (now - timedelta(minutes=1)).isoformat()


def test_yahoo_unavailable_advances_one_ticker_through_ordered_fallback(monkeypatch):
    calls = []
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(
        wallet, "_quote_worker_fetch_brapi_candidate",
        lambda ticker: (None, "request_failed"),
    )
    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "token")

    def fake_fallback(ticker, selected_provider=None):
        calls.append(selected_provider)
        if selected_provider != "hgbrasil":
            return {}
        now = datetime.now(TZ).isoformat(timespec="seconds")
        return {
            "regularMarketPrice": 12.0,
            "quoteProvider": "HG Brasil",
            "quoteLastUpdated": now,
            "quoteFetchedAt": now,
            "currency": "BRL",
        }

    monkeypatch.setattr(wallet, "_fallback_market_quote", fake_fallback)
    monkeypatch.setattr(
        wallet, "_quote_worker_store_candidate",
        lambda candidate, provider: provider == "hgbrasil",
    )

    result = wallet._quote_worker_refresh_one_fallback("PETR4")
    assert result["updated"] is True
    assert result["provider"] == "hgbrasil"
    assert calls == ["hgbrasil"]


def test_yahoo_quotes_refresh_outside_market_sessions_and_on_weekends(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "AAPL", "tipo": "stocks", "currency": "USD"},
        {"ticker": "BTC", "tipo": "cripto", "currency": "BRL"},
    ]
    yahoo_batches = []
    crypto_batches = []
    market_checks = []
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda *args, **kwargs: market_checks.append("b3"))
    monkeypatch.setattr(wallet, "us_market_session_window", lambda *args, **kwargs: market_checks.append("us"))
    monkeypatch.setattr(wallet, "_quote_worker_window_due", lambda *args, **kwargs: True)
    monkeypatch.setattr(
        wallet, "_quote_worker_download_yahoo_batch",
        lambda selected: yahoo_batches.append([item["ticker"] for item in selected]) or {},
    )
    monkeypatch.setattr(
        wallet, "_quote_worker_refresh_one_fallback",
        lambda ticker: {"ticker": ticker, "updated": False, "provider_metrics": {}},
    )
    monkeypatch.setattr(
        wallet, "_quote_worker_fetch_coingecko_batch",
        lambda selected: crypto_batches.append([item["ticker"] for item in selected]) or {},
    )
    monkeypatch.setattr(wallet, "_run_background_cache_refresh_task", lambda task: {"cached": True})

    # The worker receives no market-session/calendar gate, including weekends.
    assert wallet._quote_worker_process_active_wallet() is True
    assert yahoo_batches == [["PETR4", "AAPL"]]
    assert crypto_batches == [["BTC"]]
    assert market_checks == []



def test_brapi_without_monthly_margin_is_skipped_before_quote_request(monkeypatch):
    monkeypatch.setattr(wallet, "_brapi_token", lambda: "configured-token")
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(
        wallet, "_brapi_account_usage_snapshot",
        lambda: {
            "token_configured": True,
            "assumed": False,
            "usage": {"planName": "free", "remainingUsage": 0},
        },
    )
    monkeypatch.setattr(
        wallet, "_brapi_get",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("BRAPI não deve ser chamada sem margem mensal.")
        ),
    )

    assert wallet._quote_worker_brapi_monthly_margin()[0] == 0
    assert wallet._quote_worker_fetch_brapi_candidate("PETR4") == (None, "no_quota")


def test_hg_plan_refusal_sets_persistent_provider_cooldown(monkeypatch):
    calls = []

    class FakeResponse:
        status_code = 200
        headers = {}
        def raise_for_status(self):
            return None
        def json(self):
            return {"error": "Individual quotes require the Premium plan."}

    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "hg-token")
    monkeypatch.setattr(wallet, "_provider_get", lambda *args, **kwargs: FakeResponse())
    monkeypatch.setattr(wallet, "_provider_set_cooldown", lambda *args: calls.append(args))

    assert wallet._fallback_market_quote("PETR4", selected_provider="hgbrasil") == {}
    assert calls and calls[0][0] == "hgbrasil"
    assert calls[0][1] == wallet.HGBRASIL_PLAN_RESTRICTION_COOLDOWN_SECONDS
    assert calls[0][3] == "plan_restriction"


def test_quote_cycle_and_provider_timings_are_stored_in_sqlite(tmp_path):
    connection = sqlite3.connect(tmp_path / "quotes.db")
    now = datetime.now(TZ).replace(microsecond=0)
    store_quote_cycle_metrics(
        connection,
        {
            "cycle_id": "cycle-test",
            "started_at": now.isoformat(),
            "completed_at": now.isoformat(),
            "duration_ms": 1234.5,
            "asset_count": 25,
            "updated_count": 23,
            "failed_count": 2,
            "result": {"mode": "yahoo_batch_then_per_ticker_fallback"},
        },
        {
            "yahoo": {
                "duration_ms": 250.0, "attempts": 1,
                "success_count": 23, "failed_count": 2,
            },
            "brapi": {
                "duration_ms": 125.0, "attempts": 2,
                "success_count": 1, "failed_count": 1,
            },
        },
    )
    cycle = connection.execute(
        "SELECT duration_ms,asset_count,updated_count,failed_count FROM quote_cycle_metrics WHERE cycle_id=?",
        ("cycle-test",),
    ).fetchone()
    providers = connection.execute(
        "SELECT provider,duration_ms,attempts FROM quote_provider_metrics WHERE cycle_id=? ORDER BY provider",
        ("cycle-test",),
    ).fetchall()
    assert cycle == (1234.5, 25, 23, 2)
    assert providers == [("brapi", 125.0, 2), ("yahoo", 250.0, 1)]
    connection.close()


def test_provider_lock_policy_keeps_global_lock_for_non_quote_services():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    provider_get = source[source.index("def _provider_get("):source.index("BRAPI_ACCOUNT_USAGE_CACHE_KEY")]
    assert "_PROVIDER_REQUEST_LOCKS.setdefault(provider" in provider_get
    assert "with EXTERNAL_HTTP_REQUEST_LOCK:" in provider_get
    yahoo_batch = source[
        source.index("def _quote_worker_download_yahoo_batch("):
        source.index("def _quote_worker_fetch_coingecko_batch(")
    ]
    assert "with yahoo_lock:" in yahoo_batch


def test_us_market_window_is_independent_from_b3_session():
    result = wallet.us_market_session_window()
    assert isinstance(result, dict)
    assert {"is_session", "is_open", "open", "close"} <= set(result)





def test_quote_freshness_has_no_weekday_or_market_hours_exemption():
    moments = [
        datetime(2026, 12, 21, 9, 0, tzinfo=TZ),   # Monday before 10:00
        datetime(2026, 12, 21, 19, 0, tzinfo=TZ),  # Monday after 18:00
        datetime(2026, 12, 26, 12, 0, tzinfo=TZ),  # Saturday
    ]
    for now in moments:
        fresh_quote = {
            "regularMarketPrice": 10.0,
            "quoteLastUpdated": (now - timedelta(minutes=2)).isoformat(),
            "quoteIsStale": False,
        }
        stale_quote = {
            "regularMarketPrice": 10.0,
            "quoteLastUpdated": (now - timedelta(minutes=20)).isoformat(),
            "quoteIsStale": False,
        }
        assert wallet._quote_is_fresh_for_market(fresh_quote, now=now) is True
        assert wallet._quote_is_fresh_for_market(stale_quote, now=now) is False


def test_brapi_market_cache_ttl_has_no_weekday_or_clock_gate(monkeypatch):
    usage_snapshot = {
        "usage": {"planName": "free", "planLimit": 1000, "currentUsage": 0, "remainingUsage": None},
        "token_configured": False,
    }
    monkeypatch.setattr(wallet, "_brapi_account_usage_snapshot", lambda: usage_snapshot)

    class FrozenDateTime(datetime):
        current = datetime(2026, 12, 21, 9, 0, tzinfo=TZ)

        @classmethod
        def now(cls, tz=None):
            return cls.current.astimezone(tz) if tz else cls.current.replace(tzinfo=None)

    monkeypatch.setattr(wallet, "datetime", FrozenDateTime)
    moments = [
        datetime(2026, 12, 21, 9, 0, tzinfo=TZ),
        datetime(2026, 12, 21, 19, 0, tzinfo=TZ),
        datetime(2026, 12, 26, 12, 0, tzinfo=TZ),
    ]
    delays = []
    for moment in moments:
        FrozenDateTime.current = moment
        delays.append(wallet._brapi_market_cache_ttl())

    assert delays == [wallet.BRAPI_PLAN_MARKET_DELAYS["free"]] * 3
    assert all(delay < 12 * 60 * 60 for delay in delays)


def test_realtime_yahoo_fallback_does_not_switch_to_daily_interval_after_market_hours():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    freshness = source[
        source.index("def _quote_is_fresh_for_market("):
        source.index("def _should_use_fallback_quote(")
    ]
    cache_read = source[
        source.index("def cotacao_cacheada("):
        source.index("def _store_canonical_quote(")
    ]
    worker = source[
        source.index("def _quote_worker_process_active_wallet("):
        source.index("def _quote_worker_tick(")
    ]
    assert "def _b3_market_session_open(" in source
    assert "_b3_market_session_open(" not in freshness
    assert "_b3_market_session_open(" not in cache_read
    assert "_b3_market_session_open(" not in worker
    assert "interval': '1m' if" not in source
    assert "params={'range': '5d', 'interval': '1m'}" in source


def test_quote_worker_has_no_rotation_and_keeps_yahoo_primary_schedule():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    obsolete = (
        "QUOTE_" + "ROTATION_INTERVAL_SECONDS",
        "QUOTE_" + "YAHOO_ONLY_INTERVAL_SECONDS",
        "def _quote_" + "rotation_cycle(",
        "def _quote_" + "rotation_next(",
        "def _quote_" + "rotation_advance(",
        "def _quote_schedule_status_for_api(",
        "quote_" + "rotation",
        "b3_provider_" + "rotation",
    )
    for fragment in obsolete:
        assert fragment not in source
    assert "B3_QUOTE_REFRESH_INTERVAL_SECONDS = _bounded_int_setting('B3_QUOTE_REFRESH_INTERVAL_SECONDS', 600, 60, 3600)" in source
    worker = source[source.index("def _quote_worker_process_active_wallet("):source.index("def _quote_worker_tick(")]
    assert "_quote_worker_download_yahoo_batch(yahoo_assets)" in worker
    assert "fallback_tickers = sorted(b3_symbols - yahoo_valid_tickers)" in worker



def test_legacy_quote_seed_backfills_missing_tickers_after_partial_migration():
    connection = sqlite3.connect(":memory:")
    wallet.ensure_quotes_schema(connection)
    connection.execute(
        "CREATE TABLE wallet_snapshot_cache(cache_key TEXT PRIMARY KEY,payload_json TEXT NOT NULL)"
    )
    now = datetime.now(TZ).replace(microsecond=0)
    existing_at = now - timedelta(minutes=2)
    assert wallet.upsert_quote(
        connection,
        wallet.make_quote_candidate(
            "PETR4", 55.0, "BRL", "Yahoo Finance",
            existing_at, now, now=now
        ),
    )

    legacy_snapshots = [
        (
            "quote:PETR4",
            {
                "regularMarketPrice": 49.0,
                "quoteProvider": "BRAPI",
                "quoteLastUpdated": (now - timedelta(minutes=8)).isoformat(timespec="seconds"),
                "quoteFetchedAt": now.isoformat(timespec="seconds"),
                "currency": "BRL",
            },
        ),
        (
            "quote:VALE3",
            {
                "regularMarketPrice": 62.0,
                "quoteProvider": "BRAPI",
                "quoteLastUpdated": (now - timedelta(minutes=1)).isoformat(timespec="seconds"),
                "quoteFetchedAt": now.isoformat(timespec="seconds"),
                "currency": "BRL",
            },
        ),
    ]
    connection.executemany(
        "INSERT INTO wallet_snapshot_cache(cache_key,payload_json) VALUES(?,?)",
        [(key, wallet.json.dumps(payload)) for key, payload in legacy_snapshots],
    )
    connection.commit()

    inserted = wallet._seed_quotes_from_legacy_snapshots(connection)

    assert inserted == 1
    assert wallet.load_quote(connection, "PETR4")["regularMarketPrice"] == 55.0
    assert wallet.load_quote(connection, "VALE3")["regularMarketPrice"] == 62.0
    connection.close()
