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
    monkeypatch.setattr(wallet, "BACKGROUND_CACHE_REFRESH_STARTED_AT", -1_000_000_000)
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


def test_daily_close_fallback_tries_only_configured_close_sources_per_asset(monkeypatch):
    calls = []
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "token")

    def fake_fallback(ticker, selected_provider=None):
        calls.append((ticker, selected_provider))
        if selected_provider != "dadosb3":
            return {}
        now = datetime.now(TZ).isoformat(timespec="seconds")
        return {
            "regularMarketPrice": 12.0,
            "quoteProvider": "Dados B3",
            "quoteLastUpdated": now,
            "quoteFetchedAt": now,
            "quoteDailyClose": True,
            "quoteIsStale": True,
            "currency": "BRL",
        }

    monkeypatch.setattr(wallet, "_fallback_market_quote", fake_fallback)
    monkeypatch.setattr(
        wallet, "_quote_worker_store_candidate",
        lambda candidate, provider: provider == "dadosb3",
    )

    result = wallet._quote_worker_refresh_one_fallback(
        "HGLG11", providers=["bolsai", "dadosb3"]
    )
    assert result["updated"] is True
    assert result["provider"] == "dadosb3"
    assert calls == [("HGLG11", "bolsai"), ("HGLG11", "dadosb3")]


def test_each_quote_round_uses_one_selected_source_for_every_eligible_asset(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "VALE3", "tipo": "acao", "currency": "BRL"},
        {"ticker": "ITUB4", "tipo": "acao", "currency": "BRL"},
    ]
    calls = []
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "hgbrasil"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    source_candidates = {}
    def fake_cotacao(ticker, force_refresh=False, quote_source=None):
        calls.append((ticker, quote_source))
        now = datetime.now(TZ).isoformat(timespec="seconds")
        source_candidates[(ticker, quote_source)] = {
            "regularMarketPrice": 10, "quoteLastUpdated": now,
            "quoteFetchedAt": now, "quoteProvider": quote_source,
        }
        return source_candidates[(ticker, quote_source)]
    monkeypatch.setattr(wallet, "cotacao", fake_cotacao)
    monkeypatch.setattr(wallet, "_load_market_quote_candidate",
                        lambda ticker, provider: source_candidates.get((ticker, provider), {}))
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {"regularMarketPrice": 10})
    monkeypatch.setattr(wallet, "_quote_worker_store_candidate", lambda candidate, provider: True)
    monkeypatch.setattr(wallet, "_run_background_cache_refresh_task", lambda task: {"cached": True})

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls == [("PETR4", "yahoo"), ("VALE3", "yahoo"), ("ITUB4", "yahoo")]



def test_close_only_sources_are_never_used_when_b3_is_open_and_intraday_returns_zero(caplog, monkeypatch):
    assets = [{"ticker": "HGLG11", "tipo": "fii", "currency": "BRL"}]
    saved = {}
    now = datetime.now(TZ).replace(microsecond=0)
    calls = []
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo"])
    monkeypatch.setattr(wallet, "_quote_close_fallback_providers", lambda: ["bolsai", "dadosb3"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "cotacao", lambda ticker, force_refresh=False, quote_source=None: calls.append(quote_source) or {})
    monkeypatch.setattr(wallet, "_load_market_quote_candidate", lambda ticker, provider: {})
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {
        "regularMarketPrice": 100.0,
        "quoteLastUpdated": (now - __import__("datetime").timedelta(minutes=2)).isoformat(timespec="seconds"),
    })
    monkeypatch.setattr(wallet, "_quote_source_age_seconds", lambda quote: 120)
    monkeypatch.setattr(wallet, "_quote_worker_refresh_one_fallback",
                        lambda *args, **kwargs: (_ for _ in ()).throw(
                            AssertionError("Bolsai/Dados B3 não podem ser usados durante o pregão.")
                        ))
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls == ["yahoo"]
    payload = saved["portfolio-quote-round:v1"]
    assert payload["updated"] == 0
    assert payload["preserved"] == 1
    assert "fallback diário Bolsai/Dados B3 bloqueado" in caplog.text


def test_yahoo_429_starts_persisted_cooldown_and_immediately_tries_brapi(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "VALE3", "tipo": "acao", "currency": "BRL"},
    ]
    calls = []
    cooldown = {"yahoo": 0}
    candidates = {}
    saved = {}
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi", "hgbrasil"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: cooldown.get(provider, 0))
    monkeypatch.setattr(wallet, "_provider_set_cooldown",
                        lambda provider, seconds, status, reason: cooldown.update({provider: seconds}))
    monkeypatch.setattr(wallet, "_quote_worker_brapi_monthly_margin", lambda: (100, "verified"))

    def fake_cotacao(ticker, force_refresh=False, quote_source=None):
        calls.append((ticker, quote_source))
        if quote_source == "yahoo":
            wallet._provider_set_cooldown("yahoo", 900, 429, "simulated_429")
            raise wallet.requests.HTTPError("HTTP 429 Too Many Requests")
        now = datetime.now(TZ).isoformat(timespec="seconds")
        candidates[(ticker, quote_source)] = {
            "regularMarketPrice": 10.0,
            "quoteProvider": "BRAPI",
            "quoteLastUpdated": now,
            "quoteFetchedAt": now,
            "currency": "BRL",
        }
        return candidates[(ticker, quote_source)]

    monkeypatch.setattr(wallet, "cotacao", fake_cotacao)
    monkeypatch.setattr(wallet, "_load_market_quote_candidate",
                        lambda ticker, provider: candidates.get((ticker, provider), {}))
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {})
    monkeypatch.setattr(wallet, "_quote_worker_store_candidate", lambda candidate, provider: True)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls[0] == ("PETR4", "yahoo")
    assert [provider for _, provider in calls].count("yahoo") == 1
    assert [provider for _, provider in calls].count("brapi") == 2
    assert cooldown["yahoo"] == 900
    payload = saved["portfolio-quote-round:v1"]
    assert payload["updated"] == 2
    assert payload["cycle_immediate_advance_used"] is True


def test_zero_valid_prices_advances_immediately_only_once_in_the_intraday_cycle(monkeypatch):
    assets = [{"ticker": "PETR4", "tipo": "acao", "currency": "BRL"}]
    calls = []
    saved = {}
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi", "hgbrasil"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "_quote_worker_brapi_monthly_margin", lambda: (100, "verified"))
    monkeypatch.setattr(wallet, "cotacao",
                        lambda ticker, force_refresh=False, quote_source=None: calls.append(quote_source) or {})
    monkeypatch.setattr(wallet, "_load_market_quote_candidate", lambda ticker, provider: {})
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {})
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls == ["yahoo", "brapi"]
    payload = saved["portfolio-quote-round:v1"]
    assert payload["cycle_immediate_advance_used"] is True
    assert set(payload["cycle_attempted_providers"]) == {"yahoo", "brapi"}
    assert payload["next_provider_index"] == 2


def test_closed_b3_uses_daily_fallback_only_for_b3_assets(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "AAPL", "tipo": "stocks", "currency": "USD"},
        {"ticker": "BTC", "tipo": "cripto", "currency": "BRL"},
    ]
    calls = []
    saved = {}
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": False, "is_session": False})
    monkeypatch.setattr(wallet, "us_market_session_window", lambda: {"is_open": False, "is_session": False})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi"])
    monkeypatch.setattr(wallet, "_quote_close_fallback_providers", lambda: ["bolsai", "dadosb3"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: None)
    def fake_daily_fallback(ticker, providers=None):
        calls.append((ticker, list(providers or [])))
        return {
            "updated": True, "valid": True, "provider": "bolsai",
            "provider_metrics": {"bolsai": {"attempts": 1, "success_count": 1}},
        }
    monkeypatch.setattr(wallet, "_quote_worker_refresh_one_fallback", fake_daily_fallback)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls == [("PETR4", ["bolsai", "dadosb3"])]
    assert saved["portfolio-quote-round:v1"]["mode"] == "closing_fallback_per_asset"
    assert saved["portfolio-quote-round:v1"]["updated"] == 1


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


def test_brapi_is_skipped_for_the_entire_round_when_safe_quota_is_below_wallet_size(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "VALE3", "tipo": "acao", "currency": "BRL"},
        {"ticker": "ITUB4", "tipo": "acao", "currency": "BRL"},
    ]
    saved = {}
    now_epoch = wallet.time.time()
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {
        "updated_at": now_epoch - 901,
        "payload": {
            "intraday_provider_order": ["yahoo", "brapi"],
            "intraday_cycle_session_day": datetime.now(TZ).date().isoformat(),
            "cycle_attempted_providers": ["yahoo"],
            "cycle_valid_tickers": [],
            "cycle_immediate_advance_used": False,
            "next_provider_index": 1,
        },
    } if key == "portfolio-quote-round:v1" else None)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "_quote_worker_brapi_monthly_margin", lambda: (2, "verified"))
    monkeypatch.setattr(wallet, "cotacao", lambda *args, **kwargs: (
        (_ for _ in ()).throw(AssertionError("BRAPI deve ser pulada sem margem segura."))
    ))

    assert wallet._quote_worker_process_active_wallet() is True
    payload = saved["portfolio-quote-round:v1"]
    assert payload["skipped_providers"]["brapi"]["reason"] == "quota_insufficient"


def test_worker_skips_provider_until_its_minimum_revisit_window_expires(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "VALE3", "tipo": "acao", "currency": "BRL"},
    ]
    calls = []
    saved = {}
    now_epoch = wallet.time.time()
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {
        "updated_at": now_epoch - 901,
        "payload": {
            "intraday_provider_order": ["yahoo", "brapi"],
            "intraday_cycle_session_day": datetime.now(TZ).date().isoformat(),
            "cycle_attempted_providers": ["yahoo"],
            "cycle_valid_tickers": [],
            "cycle_immediate_advance_used": False,
            "next_provider_index": 1,
            "provider_last_run_at": {"brapi": now_epoch - 901},
        },
    } if key == "portfolio-quote-round:v1" else None)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds",
                        lambda provider: 1800 if provider == "brapi" else 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "_quote_worker_brapi_monthly_margin", lambda: (100, "verified"))

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls == []
    assert saved["portfolio-quote-round:v1"]["skipped_providers"]["brapi"]["reason"] == "minimum_interval"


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


def test_provider_lock_policy_preserves_global_lock_for_all_http_requests():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    provider_get = source[source.index("def _provider_get("):source.index("BRAPI_ACCOUNT_USAGE_CACHE_KEY")]
    assert "with EXTERNAL_HTTP_REQUEST_LOCK:" in provider_get
    assert "QUOTE_HTTP_PROVIDERS" not in provider_get


def test_usd_assets_refresh_during_us_session_when_b3_is_closed(monkeypatch):
    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "AAPL", "tipo": "stocks", "currency": "USD"},
    ]
    calls = []
    saved = {}
    source_candidates = {}
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": False, "is_session": False})
    monkeypatch.setattr(wallet, "us_market_session_window", lambda: {"is_open": True, "is_session": True})
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi", "hgbrasil"])
    monkeypatch.setattr(wallet, "_quote_close_fallback_providers", lambda: ["bolsai", "dadosb3"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)

    def fake_cotacao(ticker, force_refresh=False, quote_source=None):
        calls.append((ticker, quote_source))
        now = datetime.now(TZ).isoformat(timespec="seconds")
        source_candidates[(ticker, quote_source)] = {
            "regularMarketPrice": 10.0,
            "quoteLastUpdated": now,
            "quoteFetchedAt": now,
            "quoteProvider": quote_source,
            "currency": "USD",
        }
        return source_candidates[(ticker, quote_source)]

    monkeypatch.setattr(wallet, "cotacao", fake_cotacao)
    monkeypatch.setattr(
        wallet, "_load_market_quote_candidate",
        lambda ticker, provider: source_candidates.get((ticker, provider), {}),
    )
    monkeypatch.setattr(wallet, "_quote_worker_normalize_candidate",
                        lambda ticker, provider, raw: raw if raw else None)
    monkeypatch.setattr(wallet, "_quote_worker_store_candidate", lambda candidate, provider: True)
    monkeypatch.setattr(wallet, "_load_canonical_quote", lambda ticker: {"regularMarketPrice": 10.0})
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)

    assert wallet._quote_worker_process_active_wallet() is True
    assert calls == [("AAPL", "yahoo")]
    payload = saved["portfolio-quote-round:v1"]
    assert payload["source_providers"] == ["yahoo"]
    assert payload["active_source_count"] == 1
    assert payload["tickers"] == 1


def test_coingecko_missing_batch_ticker_is_counted_as_failed_and_marked_stale(monkeypatch):
    assets = [
        {"ticker": "BTC", "tipo": "cripto", "currency": "BRL"},
        {"ticker": "ETH", "tipo": "cripto", "currency": "BRL"},
    ]
    saved = {}
    stale = []
    _fake_quote_worker_common(monkeypatch, assets)
    monkeypatch.setattr(wallet, "b3_session_window", lambda: {"is_open": False, "is_session": False})
    monkeypatch.setattr(wallet, "us_market_session_window", lambda: {"is_open": False, "is_session": False})
    monkeypatch.setattr(wallet, "_quote_close_fallback_providers", lambda: [])
    monkeypatch.setattr(wallet, "_get_api_token",
                        lambda provider: "coingecko-token" if provider == "coingecko" else None)
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    monkeypatch.setattr(wallet, "_quote_worker_fetch_coingecko_batch",
                        lambda selected_assets: {"BTC": {"price": 100000.0}})
    monkeypatch.setattr(wallet, "_quote_worker_normalize_candidate",
                        lambda ticker, provider, raw: {"ticker": ticker} if raw else None)
    monkeypatch.setattr(wallet, "_quote_worker_store_candidate", lambda candidate, provider: True)
    monkeypatch.setattr(wallet, "_load_canonical_quote",
                        lambda ticker: {"regularMarketPrice": 1.0, "ticker": ticker})
    monkeypatch.setattr(wallet, "_quote_source_age_seconds",
                        lambda quote: wallet.QUOTE_FRESHNESS_MAX_AGE_SECONDS + 1)
    monkeypatch.setattr(wallet, "db", lambda: object())
    monkeypatch.setattr(wallet, "mark_quotes_stale",
                        lambda connection, tickers: stale.extend(tickers))
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)

    assert wallet._quote_worker_process_active_wallet() is True
    payload = saved["portfolio-quote-round:v1"]
    assert payload["tickers"] == 2
    assert payload["failed"] == 1
    assert payload["source_failures_sample"] == ["ETH"]
    assert stale == ["ETH"]


def test_us_market_window_is_independent_from_b3_session():
    result = wallet.us_market_session_window()
    assert isinstance(result, dict)
    assert {"is_session", "is_open", "open", "close"} <= set(result)



def test_yfinance_unavailable_returns_empty_batch_for_fallback(monkeypatch):
    calls = []

    def unavailable_download(**kwargs):
        calls.append(kwargs)
        raise RuntimeError("Yahoo Finance indisponível para teste.")

    fake = types.ModuleType("yfinance")
    fake.download = unavailable_download
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)

    assets = [
        {"ticker": "PETR4", "tipo": "acao", "currency": "BRL"},
        {"ticker": "VALE3", "tipo": "acao", "currency": "BRL"},
    ]
    assert wallet._quote_worker_download_yahoo_batch(assets) == {}
    assert len(calls) == 1
    assert len(calls[0]["tickers"]) == 2


def test_yahoo_cooldown_is_persisted_and_visible_from_a_new_sqlite_connection(tmp_path, monkeypatch):
    database = tmp_path / "api-state.db"

    def connect():
        connection = sqlite3.connect(database, timeout=5)
        connection.execute(
            """CREATE TABLE IF NOT EXISTS api_provider_state(
                 provider TEXT PRIMARY KEY,
                 cooldown_until REAL NOT NULL DEFAULT 0,
                 last_status_code INTEGER NOT NULL DEFAULT 0,
                 last_error TEXT NOT NULL DEFAULT ''
               )"""
        )
        connection.commit()
        return connection

    monkeypatch.setattr(wallet, "_api_cache_connection", connect)
    wallet._provider_set_cooldown("yahoo", 900, 429, "yfinance_rate_limit")

    # _provider_cooldown_remaining opens a fresh SQLite connection, just as it
    # would after a container restart.
    remaining = wallet._provider_cooldown_remaining("yahoo", now=__import__("time").time() + 1)
    assert 0 < remaining <= 900



def test_portfolio_payload_exposes_quote_currency_for_independent_market_windows():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    portfolio = source[
        source.index("def carteira("):
        source.index("def _patrimony_classification_cache_read(")
    ]
    assert "'currency':str(quote.get('currency') or '').upper()" in portfolio
    assert "'currency': str(item.get('currency') or item.get('moeda')" in source

def test_quote_rotation_status_shows_last_skipped_provider_reason(monkeypatch):
    monkeypatch.setattr(wallet, "_quote_worker_portfolio_assets", lambda: [{"ticker": "PETR4", "tipo": "acao", "currency": "BRL"}])
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["brapi", "yahoo"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda **kwargs: 900)
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 1800)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {
        "payload": {
            "source_provider": "yahoo",
            "source_name": "Yahoo Finance",
            "skipped_providers": {
                "brapi": {"reason": "quota_insufficient", "message": "Cota segura insuficiente: 1 para 3."}
            }
        }
    })
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider: 0)
    result = wallet._quote_rotation_status_for_api()
    assert result["active_source_count"] == 2
    assert result["source_revisit_seconds"] == 1800
    assert result["last_skipped"]["brapi"]["reason"] == "quota_insufficient"
    assert "Cota segura insuficiente" in result["sources"][0]["message"]
