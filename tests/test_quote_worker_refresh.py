"""Regression tests for Yahoo-first quote refresh, fallbacks and telemetry."""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import types
from datetime import datetime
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
from app.quote_engine import store_quote_cycle_metrics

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
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: None)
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


def test_rotation_slot_yahoo_does_not_call_other_apis_for_missing_tickers(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "VALE3", "tipo": "acao", "currency": "BRL"},
    ]
    fallback_calls = []
    _fake_quote_worker_common(monkeypatch, assets)
    wallet._QUOTE_ROTATION_STATE.clear()
    monkeypatch.setattr(wallet, "_quote_rotation_cycle", lambda: (["yahoo"], 35 * 60))
    monkeypatch.setattr(wallet, "_quote_worker_window_due", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "_quote_worker_download_yahoo_batch",
                        lambda selected: {"PETR4": _candidate("PETR4")})
    monkeypatch.setattr(wallet, "_quote_worker_store_candidate", lambda candidate, provider: True)
    monkeypatch.setattr(wallet, "_quote_worker_refresh_one_fallback",
                        lambda *a, **k: fallback_calls.append(a) or {"updated": True})
    monkeypatch.setattr(wallet, "_run_background_cache_refresh_task", lambda task: {"cached": True})
    assert wallet._quote_worker_process_active_wallet() is True
    assert fallback_calls == []
    # janela de 35 min ainda não venceu: nova rodada não consulta B3
    assert wallet._quote_rotation_next()[0] is None


def test_b3_rotation_cycles_brapi_hg_yahoo_every_15_minutes(monkeypatch):
    assets = [{"ticker": "PETR4", "tipo": "acao", "currency": "BRL"}]
    calls = []
    _fake_quote_worker_common(monkeypatch, assets)
    wallet._QUOTE_ROTATION_STATE.clear()
    monkeypatch.setattr(wallet, "_quote_rotation_cycle", lambda: (["yahoo", "brapi", "hgbrasil"], 900))
    monkeypatch.setattr(wallet, "_quote_worker_window_due", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "_quote_worker_download_yahoo_batch",
                        lambda selected: calls.append("yahoo") or {})
    monkeypatch.setattr(wallet, "_quote_worker_refresh_one_fallback",
                        lambda ticker, providers=(): calls.append(providers[0]) or {
                            "ticker": ticker, "updated": True, "provider_metrics": {}})
    monkeypatch.setattr(wallet, "_run_background_cache_refresh_task", lambda task: {"cached": True})
    clock = {"t": 10_000.0}
    monkeypatch.setattr(wallet.time, "time", lambda: clock["t"])
    for _ in range(4):
        wallet._quote_worker_process_active_wallet()
        clock["t"] += 600          # 10 min: ainda não é hora
        assert wallet._quote_worker_process_active_wallet() is False
        clock["t"] += 300          # completa 15 min
    assert calls == ["yahoo", "brapi", "hgbrasil", "yahoo"]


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
    wallet._QUOTE_ROTATION_STATE.clear()
    monkeypatch.setattr(wallet, "_quote_rotation_cycle", lambda: (["yahoo"], 35 * 60))
    monkeypatch.setattr(wallet, "b3_session_window", lambda *args, **kwargs: market_checks.append("b3"))
    monkeypatch.setattr(wallet, "us_market_session_window", lambda *args, **kwargs: market_checks.append("us"))
    monkeypatch.setattr(wallet, "_quote_worker_window_due", lambda *args, **kwargs: True)
    monkeypatch.setattr(
        wallet, "_quote_worker_download_yahoo_batch",
        lambda selected: yahoo_batches.append([item["ticker"] for item in selected]) or {},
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



def test_real_rotation_is_yahoo_first_and_keeps_configured_alternatives(monkeypatch):
    monkeypatch.setattr(wallet, "_brapi_token", lambda: "configured")
    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "hg-token" if provider == "hgbrasil" else "")
    cycle, interval = wallet._quote_rotation_cycle()
    assert cycle == ["yahoo", "brapi", "hgbrasil"]
    assert interval == 900


def test_rotation_restores_next_provider_from_persisted_sqlite_snapshot(monkeypatch):
    wallet._QUOTE_ROTATION_STATE.clear()
    monkeypatch.setattr(wallet, "_quote_rotation_cycle", lambda: (["yahoo", "brapi", "hgbrasil"], 900))
    completed = datetime(2026, 12, 21, 10, 0, 0, tzinfo=TZ)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {
        "payload": {"provider": "brapi", "completed_at": completed.isoformat()}
    })
    epoch = completed.timestamp()
    assert wallet._quote_rotation_next(now=epoch + 899)[0] is None
    assert wallet._quote_rotation_next(now=epoch + 900)[0] == "hgbrasil"
