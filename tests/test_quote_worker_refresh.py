"""Regression tests for the new persistent 15-minute quote worker."""
from datetime import datetime
from pathlib import Path
import os
import tempfile
from zoneinfo import ZoneInfo
_TEST_DATA = Path(tempfile.mkdtemp(prefix="lonely-wallet-clean-quote-tests-"))
os.environ.setdefault("ASSETS_DB_PATH", str(_TEST_DATA / "ativos.db"))
os.environ.setdefault("DB_PATH", str(_TEST_DATA / "legacy.db"))
os.environ.setdefault("TOKEN_DB_PATH", str(_TEST_DATA / "tokens.db"))
os.environ.setdefault("USER_DB_PATH", str(_TEST_DATA / "users.db"))
os.environ.setdefault("DATA_DIR", str(_TEST_DATA / "data"))
os.environ.setdefault("SESSION_SECRET_FILE", str(_TEST_DATA / ".session.key"))
os.environ.setdefault("API_KEYS_KEY_FILE", str(_TEST_DATA / ".api.key"))
from app import main as wallet
TZ = ZoneInfo("America/Sao_Paulo")


def test_quote_worker_starts_when_enabled_and_global_is_initialized(monkeypatch):
    # Reproduz a configuração do Docker sem iniciar chamadas HTTP reais.
    assert hasattr(wallet, "QUOTE_WORKER")
    monkeypatch.setattr(wallet, "QUOTE_WORKER", None)
    monkeypatch.setattr(wallet.app, "debug", False)
    monkeypatch.delenv("WERKZEUG_RUN_MAIN", raising=False)
    monkeypatch.setenv("LONELY_WALLET_ENABLE_QUOTE_WORKER", "1")

    instances = []

    class FakeQuoteWorker:
        def __init__(self, lease_database_path, cycle, **kwargs):
            self.lease_database_path = lease_database_path
            self.cycle = cycle
            self.started = False
            instances.append(self)

        def start(self):
            self.started = True
            return True

    monkeypatch.setattr(wallet, "QuoteWorker", FakeQuoteWorker)

    assert wallet._start_quote_worker() is True
    assert len(instances) == 1
    assert instances[0].lease_database_path == wallet.USER_DB_PATH
    assert callable(instances[0].cycle)
    assert instances[0].started is True


def test_worker_runs_one_fixed_provider_sequentially_and_persists_slot_progress(monkeypatch):
    state, candidates, calls = {}, {}, []
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {"payload": dict(state)} if state else None)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store", lambda key, payload, source="": (state.update(payload), True)[1])
    monkeypatch.setattr(wallet, "b3_session_window", lambda now=None: {"is_session": True, "is_open": True})
    monkeypatch.setattr(wallet, "_quote_worker_portfolio_assets", lambda: [{"ticker": "AAA3"}, {"ticker": "BBB4"}])
    def fake_quote(ticker, force_refresh=False, quote_source=None):
        calls.append((ticker, force_refresh, quote_source))
        candidates[ticker] = {"regularMarketPrice": 12.5, "quoteFetchedAt": "2026-12-18T10:15:02-03:00", "quoteFetchedProvider": "BRAPI"}
        return candidates[ticker]
    monkeypatch.setattr(wallet, "_quote_worker_brapi_monthly_margin", lambda: (10, "verified"))
    monkeypatch.setattr(wallet, "cotacao", fake_quote)
    monkeypatch.setattr(wallet, "_load_market_quote_candidate", lambda ticker, provider: candidates.get(ticker, {}))
    monkeypatch.setattr(wallet, "_store_market_quote_candidate", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "dashboard", lambda: {})
    now = datetime(2026, 12, 18, 10, 15, tzinfo=TZ)
    assert wallet._quote_worker_process_active_wallet(now) is True
    assert calls == [("AAA3", True, "brapi"), ("BBB4", True, "brapi")]
    assert state["completed_slot_id"] == "2026-12-18:01"
    assert state["provider"] == "brapi" and state["status"] == "completed"
    assert state["updated"] == 2
    assert wallet._quote_worker_process_active_wallet(now) is False
    assert len(calls) == 2


def test_worker_skips_hgbrasil_without_credentials_and_records_skip(monkeypatch):
    state = {}
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {"payload": dict(state)} if state else None)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store", lambda key, payload, source="": (state.update(payload), True)[1])
    monkeypatch.setattr(wallet, "b3_session_window", lambda now=None: {"is_session": True, "is_open": True})
    monkeypatch.setattr(wallet, "_quote_worker_portfolio_assets", lambda: [{"ticker": "AAA3"}])
    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "")
    monkeypatch.setattr(wallet, "cotacao", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("HG sem credencial não deve chamar API")))
    monkeypatch.setattr(wallet, "_load_market_quote_candidate", lambda *args: {})
    monkeypatch.setattr(wallet, "_store_market_quote_candidate", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "dashboard", lambda: {})
    assert wallet._quote_worker_process_active_wallet(datetime(2026, 12, 18, 10, 30, tzinfo=TZ)) is True
    assert state["provider"] == "hgbrasil" and state["skipped"] == 1
    assert state["status"] == "completed"


def test_tooltip_metadata_remains_bound_to_the_provider_that_supplied_the_price():
    quote = {"regularMarketPrice": 12.5, "quoteFetchedAt": "2026-12-18T10:15:02-03:00", "quoteFetchedProvider": "BRAPI"}
    assert wallet._quote_fetch_info_for_candidate("brapi", quote) == {
        "provider_id": "brapi", "provider_name": "BRAPI", "fetched_at": "2026-12-18T10:15:02-03:00"
    }



def test_worker_skips_brapi_when_safe_monthly_quota_is_unavailable(monkeypatch):
    state = {}
    calls = []
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: {"payload": dict(state)} if state else None)
    monkeypatch.setattr(wallet, "_wallet_snapshot_store", lambda key, payload, source="": (state.update(payload), True)[1])
    monkeypatch.setattr(wallet, "_quote_worker_portfolio_assets", lambda: [{"ticker": "AAA3"}])
    monkeypatch.setattr(wallet, "_quote_worker_brapi_monthly_margin", lambda: (0, "usage_unverified"))
    monkeypatch.setattr(wallet, "cotacao", lambda *args, **kwargs: calls.append(args) or {})
    monkeypatch.setattr(wallet, "_load_market_quote_candidate", lambda *args: {})
    monkeypatch.setattr(wallet, "_store_market_quote_candidate", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "dashboard", lambda: {})
    assert wallet._quote_worker_process_active_wallet(datetime(2026, 12, 18, 10, 15, tzinfo=TZ)) is True
    assert calls == []
    assert state["skipped"] == 1
    assert state["status"] == "completed"



def test_worker_does_not_query_on_b3_holidays_or_outside_the_exchange_session(monkeypatch):
    calls = []
    monkeypatch.setattr(wallet, "b3_session_window", lambda now=None: {"is_session": False, "is_open": False})
    monkeypatch.setattr(wallet, "cotacao", lambda *args, **kwargs: calls.append(args))
    assert wallet._quote_worker_process_active_wallet(datetime(2026, 12, 18, 10, 15, tzinfo=TZ)) is False
    assert calls == []
