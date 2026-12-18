"""Quote freshness must use the provider timestamp, not the time our server fetched it."""
import os
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

_TEST_DATA = Path(tempfile.mkdtemp(prefix="lonely-wallet-quote-tests-"))
os.environ.setdefault("ASSETS_DB_PATH", str(_TEST_DATA / "ativos.db"))
os.environ.setdefault("DB_PATH", str(_TEST_DATA / "legacy.db"))
os.environ.setdefault("TOKEN_DB_PATH", str(_TEST_DATA / "tokens.db"))
os.environ.setdefault("DATA_DIR", str(_TEST_DATA / "data"))
os.environ.setdefault("SESSION_SECRET_FILE", str(_TEST_DATA / ".session.key"))
os.environ.setdefault("API_KEYS_KEY_FILE", str(_TEST_DATA / ".api.key"))

from app import main as wallet

ROOT = Path(__file__).resolve().parents[1]
MAIN = (ROOT / "app" / "main.py").read_text(encoding="utf-8")
HTML = (ROOT / "app" / "templates" / "index.html").read_text(encoding="utf-8")


def test_cached_http_response_preserves_original_network_fetch_time():
    fetched_at = datetime(2026, 12, 17, 11, 48, tzinfo=ZoneInfo("America/Sao_Paulo")).timestamp()
    response = wallet._cached_http_response(
        b'{"ok":true}', "https://example.test/quote",
        status_code=200, stale=True, fetched_at=fetched_at,
    )
    assert response.headers["X-LonelyWallet-Cache"] == "stale"
    assert response.headers["X-LonelyWallet-Fetched-At"] == "2026-12-17T11:48:00-03:00"


def test_quote_age_uses_provider_timestamp_and_enforces_ten_minute_session_window():
    tz = ZoneInfo("America/Sao_Paulo")
    now = datetime(2026, 12, 15, 14, 0, tzinfo=tz)
    recent = (now - timedelta(minutes=5)).isoformat(timespec="seconds")
    old = (now - timedelta(minutes=11)).isoformat(timespec="seconds")

    assert wallet._b3_market_session_open(now)
    recent_quote = {"regularMarketPrice": 10.0, "quoteLastUpdated": recent}
    old_quote = {"regularMarketPrice": 10.0, "quoteLastUpdated": old}
    assert wallet._quote_source_age_seconds(recent_quote, now) == 300
    assert wallet._quote_is_fresh_for_market(recent_quote, now)
    assert not wallet._quote_is_fresh_for_market(old_quote, now)
    assert not wallet._quote_is_fresh_for_market({"quoteLastUpdated": "2026-12-15"}, now)
    assert not wallet._quote_is_fresh_for_market(
        {"quoteLastUpdated": recent, "quoteIsStale": True}, now
    )


def test_market_quote_cache_uses_the_refresh_delay_of_the_authenticated_brapi_plan():
    cache_policy = MAIN[
        MAIN.index("BRAPI_PLAN_MARKET_DELAYS ="):
        MAIN.index("def _brapi_get(", MAIN.index("BRAPI_PLAN_MARKET_DELAYS ="))
    ]
    assert "'free': 30 * 60" in cache_policy
    assert "'startup': 15 * 60" in cache_policy
    assert "'pro': 5 * 60" in cache_policy
    assert "'business': 5 * 60" in cache_policy
    assert "cache_ttl=quote_cache_ttl" in MAIN[
        MAIN.index("def cotacao(ticker, force_refresh=False, quote_source=None):"):
        MAIN.index("def _investidor10_market_quote(ticker):")
    ]
    assert "QUOTE_FRESHNESS_MAX_AGE_SECONDS = 10 * 60" in MAIN


def test_quote_cache_interval_respects_remaining_monthly_quota_and_portfolio_size():
    now = datetime(2026, 12, 16, 14, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
    window_end = (now + timedelta(days=30)).isoformat()
    free = wallet._brapi_quote_cache_ttl_for_usage(
        {"planName": "free", "remainingUsage": 1000,
         "usageWindow": {"end": window_end}},
        asset_count=20, now=now, token_configured=True
    )
    startup = wallet._brapi_quote_cache_ttl_for_usage(
        {"planName": "startup", "remainingUsage": 150000,
         "usageWindow": {"end": window_end}},
        asset_count=20, now=now, token_configured=True
    )
    pro = wallet._brapi_quote_cache_ttl_for_usage(
        {"planName": "pro", "remainingUsage": 500000,
         "usageWindow": {"end": window_end}},
        asset_count=20, now=now, token_configured=True
    )
    assert free > startup > pro
    assert free >= 30 * 60
    assert startup >= 15 * 60
    assert pro >= 5 * 60


def test_quote_cache_pauses_until_quota_window_reopens_when_no_requests_remain():
    now = datetime(2026, 12, 16, 14, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
    available_at = (now + timedelta(hours=6)).isoformat()
    ttl = wallet._brapi_quote_cache_ttl_for_usage(
        {"planName": "free", "remainingUsage": 0,
         "usageWindow": {"end": (now + timedelta(days=10)).isoformat(),
                         "availableAt": available_at}},
        asset_count=15, now=now, token_configured=True
    )
    assert ttl >= 6 * 60 * 60


def test_public_sandbox_uses_provider_delay_without_assuming_monthly_authenticated_quota():
    now = datetime(2026, 12, 16, 14, 0, tzinfo=ZoneInfo("America/Sao_Paulo"))
    ttl = wallet._brapi_quote_cache_ttl_for_usage(
        {"planName": "free", "remainingUsage": None,
         "usageWindow": {}},
        asset_count=20, now=now, token_configured=False
    )
    assert ttl == 30 * 60


def test_investidor10_has_no_verifiable_timestamp_and_is_excluded_from_live_rotation():
    fallback = MAIN[
        MAIN.index("def _fallback_market_quote(ticker, current_quote=None, selected_provider=None):"):
        MAIN.index("def _load_sgs_cache_from_disk(", MAIN.index("def _fallback_market_quote(ticker, current_quote=None, selected_provider=None):"))
    ]
    i10 = MAIN[
        MAIN.index("def _investidor10_market_quote(ticker):"):
        MAIN.index("def _fallback_market_quote(ticker, current_quote=None, selected_provider=None):")
    ]
    quote_flow = MAIN[
        MAIN.index("def cotacao(ticker, force_refresh=False, quote_source=None):"):
        MAIN.index("def _investidor10_market_quote(ticker):")
    ]
    assert "_investidor10_market_quote" not in fallback
    assert "_investidor10_market_quote" not in quote_flow
    assert "def _quote_rotation_providers()" in MAIN
    assert "parse_favorite_asset_quote" in i10
    assert "'quoteLastUpdated': None" in i10
    assert "'quoteIsStale': True" in i10
    assert "'quoteTimestampUnavailable': True" in i10
    assert "horário não informado" in i10
    assert "quoteTimestampUnavailable" in MAIN



def test_portfolio_exposes_api_fetch_time_and_tooltip_prioritizes_it_over_trade_time():
    assert "'cotacao_ultima_consulta':quote.get('quoteFetchedAt')" in MAIN
    assert "'cotacao_api_consultada':quote.get('quoteFetchedProvider') or quote.get('quoteProvider') or quote_source" in MAIN
    assert "function quoteUpdatedHint(apiName,fetchedAt)" in HTML
    assert "quoteUpdatedHint(i.cotacao_api_consultada||i.cotacao_origem,i.cotacao_ultima_consulta)" in HTML
    assert "return `${provider}\\n${dateText} às ${timeText}`" in HTML
    assert "Horário da cotação não informado pela fonte" not in HTML
    assert "Último pregão informado pela fonte" not in HTML
    assert "Horário da cotação informado pela fonte" not in HTML



def test_fallback_comparison_uses_the_newest_market_timestamp_not_a_fresh_response():
    current = {
        "regularMarketPrice": 10.0,
        "quoteProvider": "brapi",
        "quoteLastUpdated": "2026-12-16T14:10:00-03:00",
    }
    older_fallback = {
        "regularMarketPrice": 11.0,
        "quoteProvider": "Yahoo Finance",
        "quoteLastUpdated": "2026-12-16T14:08:00-03:00",
        "quoteFetchedAt": "2026-12-16T14:20:00-03:00",
    }
    newer_fallback = {
        "regularMarketPrice": 12.0,
        "quoteProvider": "HG Brasil",
        "quoteLastUpdated": "2026-12-16T14:12:00-03:00",
        "quoteFetchedAt": "2026-12-16T14:12:01-03:00",
    }
    undated_fallback = {
        "regularMarketPrice": 13.0,
        "quoteProvider": "Investidor10 · horário não informado",
        "quoteLastUpdated": None,
        "quoteTimestampUnavailable": True,
        "quoteFetchedAt": "2026-12-16T14:30:00-03:00",
    }

    assert wallet._should_use_fallback_quote(current, older_fallback) is False
    assert wallet._should_use_fallback_quote(current, newer_fallback) is True
    assert wallet._should_use_fallback_quote(current, undated_fallback) is False
    assert wallet._should_use_fallback_quote(
        {"regularMarketPrice": 10.0, "quoteProvider": "brapi"},
        newer_fallback,
    ) is True


def test_intraday_rotation_is_yahoo_first_and_excludes_daily_close_sources(monkeypatch):
    configured = {
        "hgbrasil": "hg-token",
        "bolsai": "bolsai-token",
        "dadosb3": "dadosb3-token",
    }
    monkeypatch.setattr(wallet, "_brapi_token", lambda: "brapi-token")
    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: configured.get(provider))
    monkeypatch.setattr(wallet, "LONELY_WALLET_QUOTE_ROUND_SECONDS", 900)

    providers = wallet._quote_rotation_providers()
    assert providers == ["yahoo", "brapi", "hgbrasil"]
    assert wallet._quote_close_fallback_providers() == ["bolsai", "dadosb3"]
    assert wallet._quote_rotation_interval_seconds(providers=providers) == 900
    assert 900 * len(providers) == 45 * 60
    assert [wallet._quote_rotation_source_for_index(i, providers) for i in range(4)] == [
        "yahoo", "brapi", "hgbrasil", "yahoo"
    ]


def test_single_source_respects_at_least_thirty_minutes_or_source_minimum(monkeypatch):
    monkeypatch.setattr(wallet, "LONELY_WALLET_QUOTE_ROUND_SECONDS", 900)
    monkeypatch.setattr(wallet, "_quote_rotation_provider_cache_ttl", lambda: 45 * 60)
    assert wallet._quote_rotation_interval_seconds(providers=["brapi"]) == 45 * 60
    assert wallet._quote_rotation_interval_seconds(providers=["yahoo"]) == 30 * 60


def test_quote_rotation_interval_uses_configured_round_seconds_for_two_sources(monkeypatch):
    monkeypatch.setattr(wallet, "LONELY_WALLET_QUOTE_ROUND_SECONDS", 1200)
    assert wallet._quote_rotation_interval_seconds(providers=["brapi", "yahoo"]) == 1200


def test_fallback_fetches_only_the_explicitly_selected_secondary_provider(monkeypatch):
    calls = []
    candidates = {}

    class FakeResponse:
        status_code = 200
        headers = {"X-LonelyWallet-Fetched-At": "2026-12-16T14:06:00-03:00"}
        def raise_for_status(self):
            return None
        def json(self):
            return {"results": [{
                "ticker": "B3:ABCD",
                "symbol": "ABCD",
                "name": "Empresa ABCD",
                "quote": {
                    "value": 10.0,
                    "change_percent": 1.2,
                    "updated_at": "2026-12-16T14:05:00-03:00",
                },
            }]}

    def fake_provider_get(provider, url, **kwargs):
        calls.append((provider, kwargs.get("cache_ttl"), kwargs.get("stale_ttl")))
        return FakeResponse()

    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "hg-token")
    monkeypatch.setattr(wallet, "_provider_get", fake_provider_get)
    monkeypatch.setattr(wallet, "_brapi_market_cache_ttl", lambda: 0)
    monkeypatch.setattr(wallet, "_load_market_quote_candidate",
                        lambda ticker, provider: candidates.get(provider, {}))
    monkeypatch.setattr(wallet, "_store_market_quote_candidate",
                        lambda ticker, provider, payload: candidates.__setitem__(provider, dict(payload)) or True)

    result = wallet._fallback_market_quote("ABCD", selected_provider="hgbrasil")
    assert calls == [("hgbrasil", 0, 7 * 86400)]
    assert result["quoteProvider"] == "HG Brasil"
    assert result["quoteFetchedAt"] == "2026-12-16T14:06:00-03:00"


def test_active_quote_worker_uses_intraday_sources_and_one_immediate_advance():
    worker = MAIN[
        MAIN.index("def _quote_worker_process_active_wallet():"):
        MAIN.index("def _quote_worker_tick():")
    ]
    assert "selected_provider, selected_index, selected_assets = select_intraday_provider(" in worker
    assert "cotacao(ticker, force_refresh=True, quote_source=provider)" in worker
    assert "_quote_worker_download_yahoo_batch" not in worker
    assert "ThreadPoolExecutor" not in worker
    assert "intraday_providers" in worker
    assert "cycle_immediate_advance_used" in worker
    assert "if source_success_count == 0" in worker
    assert "nenhum segundo avanço imediato será feito neste ciclo" in worker
    assert "_quote_worker_brapi_monthly_margin()" in worker
    assert "next_provider_index" in worker


def test_cotacao_contacts_only_the_selected_secondary_source(monkeypatch):
    ticker = "QFRESH3"
    fallback_calls = []
    now = datetime(2026, 12, 16, 14, 20, tzinfo=ZoneInfo("America/Sao_Paulo"))
    quote_candidate = {
        "regularMarketPrice": 10.8,
        "quoteProvider": "Yahoo Finance",
        "quoteLastUpdated": (now - timedelta(minutes=1)).isoformat(timespec="seconds"),
        "quoteFetchedAt": now.isoformat(timespec="seconds"),
    }

    def fallback(symbol, current_quote=None, selected_provider=None):
        fallback_calls.append(selected_provider)
        return None

    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["brapi", "hgbrasil", "yahoo"])
    monkeypatch.setattr(wallet, "_fallback_market_quote", fallback)
    monkeypatch.setattr(wallet, "_brapi_get", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("BRAPI não pode ser consultada durante o ciclo selecionado para Yahoo.")
    ))
    monkeypatch.setattr(wallet, "_load_market_quote_candidate",
                        lambda symbol, provider: quote_candidate if provider == "yahoo" else {})
    monkeypatch.setattr(wallet, "_enrich_quote_fundamentals", lambda _ticker, quote: quote)
    monkeypatch.setattr(wallet, "_save_last_valid_quote", lambda _ticker, _quote: None)
    monkeypatch.setattr(wallet, "_b3_market_session_open", lambda _now=None: False)
    monkeypatch.setitem(wallet.CACHE, ticker, (0, {}))

    try:
        quote = wallet.cotacao(ticker, force_refresh=True, quote_source="yahoo")
    finally:
        wallet.CACHE.pop(ticker, None)

    assert fallback_calls == ["yahoo"]
    assert quote["regularMarketPrice"] == 10.8
    assert quote["quoteProvider"] == "Yahoo Finance"


def test_cotacao_contacts_only_brapi_when_brapi_is_selected(monkeypatch):
    ticker = "QBRAPI3"
    brapi_candidate = {
        "regularMarketPrice": 15.0,
        "quoteProvider": "brapi",
        "quoteLastUpdated": "2026-12-16T14:18:00-03:00",
        "quoteFetchedAt": "2026-12-16T14:18:01-03:00",
    }
    brapi_calls = []

    class FakeResponse:
        headers = {}
        def raise_for_status(self):
            return None
        def json(self):
            return {"results": [dict(brapi_candidate)]}

    def fake_brapi_get(*args, **kwargs):
        brapi_calls.append(True)
        return FakeResponse()

    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["brapi", "hgbrasil", "yahoo"])
    monkeypatch.setattr(wallet, "_brapi_token", lambda: "")
    monkeypatch.setattr(wallet, "_brapi_portfolio_quote_cache_ttl", lambda _ticker: 1800)
    monkeypatch.setattr(wallet, "_brapi_get", fake_brapi_get)
    monkeypatch.setattr(wallet, "_store_market_quote_candidate", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "_load_market_quote_candidate",
                        lambda symbol, provider: brapi_candidate if provider == "brapi" else {})
    monkeypatch.setattr(wallet, "_fallback_market_quote", lambda *args, **kwargs: (_ for _ in ()).throw(
        AssertionError("Fontes secundárias não podem ser consultadas durante o ciclo BRAPI.")
    ))
    monkeypatch.setattr(wallet, "_enrich_quote_fundamentals", lambda _ticker, quote: quote)
    monkeypatch.setattr(wallet, "_save_last_valid_quote", lambda _ticker, _quote: None)
    monkeypatch.setattr(wallet, "_b3_market_session_open", lambda _now=None: False)
    monkeypatch.setitem(wallet.CACHE, ticker, (0, {}))

    try:
        quote = wallet.cotacao(ticker, force_refresh=True, quote_source="brapi")
    finally:
        wallet.CACHE.pop(ticker, None)

    assert brapi_calls == [True]
    assert quote["regularMarketPrice"] == 15.0
    assert quote["quoteProvider"] == "brapi"



def test_automatic_quote_rotation_runs_only_inside_b3_market_session():
    assert "quote_round_due = bool(quote_tickers) and _b3_market_session_open() and (" in MAIN
    assert "def _b3_market_session_open(now=None):" in MAIN


def test_b3_market_session_opens_and_closes_at_configured_times():
    tz = ZoneInfo("America/Sao_Paulo")
    before_open = datetime(2026, 12, 17, 9, 59, tzinfo=tz)
    at_open = datetime(2026, 12, 17, 10, 0, tzinfo=tz)
    at_close = datetime(2026, 12, 17, 17, 55, tzinfo=tz)
    after_close = datetime(2026, 12, 17, 17, 56, tzinfo=tz)
    weekend = datetime(2026, 12, 19, 12, 0, tzinfo=tz)

    assert wallet._b3_market_session_open(before_open) is False
    assert wallet._b3_market_session_open(at_open) is True
    assert wallet._b3_market_session_open(at_close) is True
    assert wallet._b3_market_session_open(after_close) is False
    assert wallet._b3_market_session_open(weekend) is False


def test_failed_secondary_quote_keeps_the_previous_persisted_candidate(monkeypatch):
    previous = {
        "regularMarketPrice": 12.34,
        "quoteProvider": "HG Brasil",
        "quoteLastUpdated": "2026-12-17T14:20:00-03:00",
        "quoteFetchedAt": "2026-12-17T14:20:01-03:00",
        "quoteIsStale": False,
    }
    calls = []

    def failing_provider_get(provider, url, **kwargs):
        calls.append(provider)
        raise wallet.requests.RequestException("falha temporária simulada")

    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "hg-token")
    monkeypatch.setattr(wallet, "_provider_get", failing_provider_get)
    monkeypatch.setattr(wallet, "_load_market_quote_candidate",
                        lambda ticker, provider: previous if provider == "hgbrasil" else {})
    monkeypatch.setattr(wallet, "_store_market_quote_candidate",
                        lambda *args, **kwargs: (_ for _ in ()).throw(
                            AssertionError("Uma falha não pode sobrescrever a cotação em cache.")
                        ))

    quote = wallet._fallback_market_quote("ABCD", selected_provider="hgbrasil")
    assert calls == ["hgbrasil"]
    assert quote == previous


def test_quote_round_stops_at_market_close_and_retries_same_provider_next_session(monkeypatch):
    calls = []
    saved = {}
    session_states = iter([True, False])

    def fake_quote(ticker, force_refresh=False, quote_source=None):
        calls.append((ticker, force_refresh, quote_source))
        return {
            "regularMarketPrice": 10.0,
            "quoteProvider": quote_source,
            "quoteLastUpdated": "2026-12-17T17:54:00-03:00",
        }

    monkeypatch.setattr(wallet, "cotacao", fake_quote)
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["brapi", "hgbrasil", "yahoo"])
    monkeypatch.setattr(wallet, "_quote_rotation_interval_seconds", lambda: 600)
    monkeypatch.setattr(wallet, "_b3_market_session_open", lambda: next(session_states))
    monkeypatch.setattr(wallet, "_wallet_snapshot_store",
                        lambda key, payload, source="": saved.update({key: dict(payload)}) or True)
    monkeypatch.setattr(wallet, "DASHBOARD_FULL_REFRESH_LOCK",
                        type("Lock", (), {"locked": lambda self: True})())

    result = wallet._run_background_cache_refresh_task((
        "portfolio-quotes-round",
        {"tickers": ["ABCD", "EFGH", "IJKL"], "quote_source": "yahoo", "next_provider_index": 0},
    ))
    assert calls == [("ABCD", True, "yahoo")]
    assert result["market_closed"] is True
    assert saved["portfolio-quote-round:v1"]["round_incomplete_market_closed"] is True
    assert saved["portfolio-quote-round:v1"]["next_provider_index"] == 2



def test_rotation_plan_ttl_uses_persisted_usage_without_calling_brapi(monkeypatch):
    token = "brapi-secret-for-test"
    fingerprint = wallet.hashlib.sha256(token.encode("utf-8")).hexdigest()[:20]
    cached_payload = {
        "payload": {
            "token_fingerprint": fingerprint,
            "usage": {"planName": "free"},
        }
    }

    monkeypatch.setattr(wallet, "_b3_market_session_open", lambda: True)
    monkeypatch.setattr(wallet, "_brapi_token", lambda: token)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: cached_payload)
    monkeypatch.setattr(wallet, "_brapi_account_usage_snapshot", lambda: (_ for _ in ()).throw(
        AssertionError("O rodízio não deve consultar o endpoint de uso da BRAPI.")
    ))

    assert wallet._quote_rotation_provider_cache_ttl() == 30 * 60





def test_tooltip_fetch_time_uses_latest_successful_source_even_when_price_source_is_older():
    candidates = {
        "brapi": {
            "regularMarketPrice": 10.0,
            "quoteLastUpdated": "2026-12-17T12:10:00-03:00",
            "quoteFetchedAt": "2026-12-17T12:11:00-03:00",
        },
        "yahoo": {
            "regularMarketPrice": 9.9,
            "quoteLastUpdated": "2026-12-17T12:09:00-03:00",
            "quoteFetchedAt": "2026-12-17T12:25:00-03:00",
        },
        "hgbrasil": {
            "regularMarketPrice": 10.1,
            "quoteLastUpdated": "2026-12-17T12:08:00-03:00",
            "quoteFetchedAt": "2026-12-17T12:20:00-03:00",
        },
    }

    assert wallet._latest_quote_fetch_at(candidates) == "2026-12-17T12:25:00-03:00"
    assert wallet._latest_quote_fetch_at({
        "brapi": candidates["brapi"],
        "yahoo": {"regularMarketPrice": 9.9, "quoteFetchedAt": None},
    }) == "2026-12-17T12:11:00-03:00"


def test_quote_flow_binds_tooltip_metadata_to_the_candidate_that_supplies_the_price():
    quote_flow = MAIN[
        MAIN.index("def cotacao(ticker, force_refresh=False, quote_source=None):"):
        MAIN.index("def _investidor10_market_quote(ticker):")
    ]
    assert "(provider, candidate)" in quote_flow
    assert "selected_candidate_provider, selected_candidate = max(" in quote_flow
    assert "_quote_fetch_info_for_candidate(\n        selected_candidate_provider, selected_candidate" in quote_flow
    assert "latest_fetch_info = _latest_quote_fetch_info(cached_candidates)" not in quote_flow





def test_tooltip_fetch_metadata_follows_the_displayed_price_source_not_the_latest_api_call():
    candidates = {
        "brapi": {
            "regularMarketPrice": 10.0,
            "quoteProvider": "brapi",
            "quoteLastUpdated": "2026-12-17T12:10:00-03:00",
            "quoteFetchedAt": "2026-12-17T12:11:00-03:00",
        },
        "yahoo": {
            "regularMarketPrice": 9.9,
            "quoteProvider": "Yahoo Finance",
            "quoteLastUpdated": "2026-12-17T12:09:00-03:00",
            "quoteFetchedAt": "2026-12-17T12:25:00-03:00",
        },
    }

    # BRAPI's market timestamp wins, so the displayed quote tooltip must stay
    # paired with BRAPI's fetch time rather than Yahoo's later, non-winning call.
    info = wallet._quote_fetch_info_for_candidate("brapi", candidates["brapi"])
    assert info == {
        "provider_id": "brapi",
        "provider_name": "BRAPI",
        "fetched_at": "2026-12-17T12:11:00-03:00",
    }

    # When Yahoo supplies the winning market timestamp, its own fetch metadata follows it.
    info = wallet._quote_fetch_info_for_candidate("yahoo", candidates["yahoo"])
    assert info == {
        "provider_id": "yahoo",
        "provider_name": "Yahoo Finance",
        "fetched_at": "2026-12-17T12:25:00-03:00",
    }


def test_latest_quote_fetch_info_keeps_api_name_and_timestamp_from_same_cache_record():
    candidates = {
        "brapi": {
            "regularMarketPrice": 10.0,
            "quoteFetchedAt": "2026-12-17T12:11:00-03:00",
        },
        "yahoo": {
            "regularMarketPrice": 9.9,
            "quoteFetchedAt": "2026-12-17T12:25:00-03:00",
        },
        "hgbrasil": {
            "regularMarketPrice": 10.1,
            "quoteFetchedAt": "2026-12-17T12:20:00-03:00",
        },
    }

    info = wallet._latest_quote_fetch_info(candidates)
    assert info == {
        "provider_id": "yahoo",
        "provider_name": "Yahoo Finance",
        "fetched_at": "2026-12-17T12:25:00-03:00",
    }


def test_portfolio_payload_exposes_api_name_for_quote_tooltip():
    assert "'cotacao_api_consultada':quote.get('quoteFetchedProvider') or quote.get('quoteProvider') or quote_source" in MAIN
    assert "'cotacao_api_consultada': quote.get('quoteFetchedProvider') or quote.get('quoteProvider') or 'API'" in MAIN



def test_daily_market_close_timestamp_uses_b3_close_and_preserves_trade_date():
    assert wallet._daily_market_close_timestamp("2026-12-16") == "2026-12-16T17:55:00-03:00"
    assert wallet._daily_market_close_timestamp("invalid-date") is None


def test_bolsai_fii_daily_quote_is_cached_and_marked_as_end_of_day(monkeypatch):
    calls = []

    class FakeResponse:
        headers = {"X-LonelyWallet-Fetched-At": "2026-12-17T10:06:00-03:00"}
        def raise_for_status(self):
            return None
        def json(self):
            return {
                "ticker": "HGLG11",
                "close_price": 162.45,
                "reference_date": "2026-12-16",
            }

    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "bolsai-token")
    monkeypatch.setattr(wallet, "_asset_type_map", lambda: {"HGLG11": "fii"})
    monkeypatch.setattr(wallet, "_provider_get", lambda provider, url, **kwargs: (
        calls.append((provider, url, kwargs.get("cache_ttl"), kwargs.get("headers"))) or FakeResponse()
    ))
    monkeypatch.setattr(wallet, "_store_market_quote_candidate", lambda ticker, provider, candidate: True)

    quote = wallet._fallback_daily_quote_candidate("HGLG11", "bolsai")
    assert calls[0][0] == "bolsai"
    assert calls[0][1].endswith("/api/v1/fiis/HGLG11")
    assert calls[0][2] == 30 * 60
    assert calls[0][3]["X-API-Key"] == "bolsai-token"
    assert quote["regularMarketPrice"] == 162.45
    assert quote["quoteLastUpdated"] == "2026-12-16T17:55:00-03:00"
    assert quote["quoteDailyClose"] is True
    assert quote["quoteIsStale"] is True


def test_dadosb3_stock_daily_quote_reads_latest_valuation_close(monkeypatch):
    calls = []

    class FakeResponse:
        headers = {"X-LonelyWallet-Fetched-At": "2026-12-17T10:12:00-03:00"}
        def raise_for_status(self):
            return None
        def json(self):
            return {
                "empresa": {"ticker": "PETR4"},
                "itens": {
                    "pl": {"valor_preco_atual": 38.21, "data_preco_atual": "2026-12-16"},
                    "pvp": {"valor_preco_atual": 38.21, "data_preco_atual": "2026-12-16"},
                },
            }

    monkeypatch.setattr(wallet, "_get_api_token", lambda provider: "dadosb3-token")
    monkeypatch.setattr(wallet, "_asset_type_map", lambda: {"PETR4": "acao"})
    monkeypatch.setattr(wallet, "_provider_get", lambda provider, url, **kwargs: (
        calls.append((provider, url, kwargs.get("cache_ttl"), kwargs.get("headers"))) or FakeResponse()
    ))
    monkeypatch.setattr(wallet, "_store_market_quote_candidate", lambda ticker, provider, candidate: True)

    quote = wallet._fallback_daily_quote_candidate("PETR4", "dadosb3")
    assert calls[0][0] == "dadosb3"
    assert calls[0][1].endswith("/empresas/PETR4/veredito")
    assert calls[0][2] == 30 * 60
    assert calls[0][3]["X-API-Key"] == "dadosb3-token"
    assert quote["regularMarketPrice"] == 38.21
    assert quote["quoteLastUpdated"] == "2026-12-16T17:55:00-03:00"
    assert quote["quoteDailyClose"] is True
    assert quote["quoteIsStale"] is True


def test_daily_quote_sources_are_available_as_quote_candidates_not_intraday_freshness_sources():
    assert "'bolsai': 'Bolsai · fechamento diário'" in MAIN
    assert "'dadosb3': 'Dados B3 · fechamento diário'" in MAIN
    assert "'quoteDailyClose':True" in MAIN
    assert "base_cache_ttl = max(1, int(QUOTE_SOURCE_MIN_INTERVAL_SECONDS.get(provider, 30 * 60)))" in MAIN



def test_daily_close_sources_are_only_per_asset_fallbacks_and_never_intraday_rotation():
    rotation = MAIN[
        MAIN.index("def _quote_rotation_providers():"):
        MAIN.index("def _quote_close_fallback_providers():")
    ]
    daily = MAIN[
        MAIN.index("def _quote_close_fallback_providers():"):
        MAIN.index("QUOTE_SOURCE_MIN_INTERVAL_SECONDS =")
    ]
    fallback = MAIN[
        MAIN.index("def _quote_worker_refresh_one_fallback("):
        MAIN.index("def _record_quote_cycle_metrics(", MAIN.index("def _quote_worker_refresh_one_fallback("))
    ]
    worker = MAIN[
        MAIN.index("def _quote_worker_process_active_wallet():"):
        MAIN.index("def _quote_worker_tick():")
    ]
    assert "providers = ['yahoo']" in rotation
    assert "providers.append('brapi')" in rotation
    assert "providers.append('hgbrasil')" in rotation
    assert "'bolsai'" not in rotation and "'dadosb3'" not in rotation
    assert "for provider in ('bolsai', 'dadosb3'):" in daily
    assert "per-asset fallback after B3 has closed" in fallback
    assert "elif cycle_complete:" in worker
    cycle_complete = worker[worker.index("elif cycle_complete:"):worker.index("else:", worker.index("elif cycle_complete:"))]
    assert "close_fallback_targets" not in cycle_complete
    assert "B3 permanece aberta; fallback diário Bolsai/Dados B3 bloqueado" in worker




def test_page_reload_advances_one_quote_provider_per_reload(monkeypatch):
    configured = ["yahoo", "brapi", "hgbrasil"]
    saved = {"payload": {"next_provider_index": 2}}
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: configured)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get",
                        lambda key: saved if key == "portfolio-quote-round:v1" else None)
    # This test isolates the persisted round-robin cursor from live account limits.
    monkeypatch.setattr(wallet, "_quote_rotation_source_min_interval_seconds", lambda provider: 0)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider, now=None: 0)

    selected, next_index, providers = wallet._quote_source_for_page_reload()

    assert providers == configured
    assert selected == "hgbrasil"
    assert next_index == 0

    saved["payload"]["next_provider_index"] = 4
    selected, next_index, _ = wallet._quote_source_for_page_reload()
    assert selected == "brapi"
    assert next_index == 2


def test_page_quote_refresh_uses_persisted_ten_minute_success_window_and_cooldowns(monkeypatch):
    now = 20_000.0
    saved = {"payload": {"last_successful_refresh_epoch": now - 599}}
    monkeypatch.setattr(wallet, "_quote_rotation_providers", lambda: ["yahoo", "brapi"])
    monkeypatch.setattr(wallet, "_wallet_snapshot_get",
                        lambda key: saved if key == "portfolio-quote-round:v1" else None)
    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider, now=None: 0)

    assert not wallet._quote_page_refresh_due(now=now)
    saved["payload"]["last_successful_refresh_epoch"] = now - 600
    assert wallet._quote_page_refresh_due(now=now)

    monkeypatch.setattr(wallet, "_provider_cooldown_remaining", lambda provider, now=None: 120)
    assert not wallet._quote_page_refresh_due(now=now)


def test_portfolio_passes_the_page_reload_provider_to_each_sequential_quote(monkeypatch):
    portfolio = MAIN[
        MAIN.index("def carteira(use_cached_quotes=False, force_refresh_quotes=False"):
        MAIN.index("def _patrimony_classification_cache_read(")
    ]
    assert "quote_source=None" in portfolio
    assert "_cotacao_worker(ticker, True, quote_source=quote_source)" in portfolio
    assert "if quote_source else _cotacao_worker(ticker, True)" in portfolio

def test_quote_worker_uses_one_sequential_source_per_round_without_yahoo_batch():
    worker = MAIN[
        MAIN.index("def _quote_worker_process_active_wallet():"):
        MAIN.index("def _quote_worker_tick():")
    ]

    assert "selected_provider, selected_index, selected_assets = select_intraday_provider(" in worker
    assert "cotacao(ticker, force_refresh=True, quote_source=provider)" in worker
    assert "_quote_worker_download_yahoo_batch" not in worker
    assert "ThreadPoolExecutor" not in worker
    assert "next_provider_index" in worker
    assert "_quote_worker_fetch_coingecko_batch(crypto_assets)" in worker
    assert "intraday_providers" in worker
    assert "cycle_immediate_advance_used" in worker


def test_daily_quote_api_cache_uses_its_configured_revisit_window():
    daily_fallback = MAIN[
        MAIN.index("def _fallback_daily_quote_candidate(ticker, provider):"):
        MAIN.index("def _fallback_market_quote(ticker, current_quote=None, selected_provider=None):")
    ]
    assert "'bolsai': 30 * 60" in MAIN
    assert "'dadosb3': 30 * 60" in MAIN
    assert "base_cache_ttl = max(1, int(QUOTE_SOURCE_MIN_INTERVAL_SECONDS.get(provider, 30 * 60)))" in daily_fallback

def test_brapi_rotation_window_uses_persisted_quota_without_a_usage_api_call(monkeypatch):
    token = "brapi-token-for-test"
    fingerprint = wallet.hashlib.sha256(token.encode("utf-8")).hexdigest()[:20]
    cached_usage = {
        "planName": "free",
        "remainingUsage": 73,
        "usageWindow": {"end": "2027-01-16T00:00:00-03:00"},
    }
    cached = {
        "updated_at": 12345,
        "payload": {"token_fingerprint": fingerprint, "usage": cached_usage},
    }
    observed = {}

    monkeypatch.setattr(wallet, "_b3_market_session_open", lambda *args, **kwargs: True)
    monkeypatch.setattr(wallet, "_brapi_token", lambda: token)
    monkeypatch.setattr(wallet, "_wallet_snapshot_get", lambda key: cached)
    monkeypatch.setattr(
        wallet, "_brapi_usage_adjust_local_requests",
        lambda usage, updated_at: {**usage, "remainingUsage": usage["remainingUsage"] - 3},
    )
    monkeypatch.setattr(wallet, "_brapi_market_asset_count", lambda: 20)

    def quote_ttl(usage, asset_count, token_configured):
        observed.update(usage=usage, asset_count=asset_count, token_configured=token_configured)
        return 4321

    monkeypatch.setattr(wallet, "_brapi_quote_cache_ttl_for_usage", quote_ttl)
    monkeypatch.setattr(
        wallet, "_brapi_account_usage_snapshot",
        lambda: (_ for _ in ()).throw(AssertionError("Não deve consultar a API de uso ao agendar.")),
    )

    assert wallet._quote_rotation_provider_cache_ttl() == 4321
    assert observed["usage"]["remainingUsage"] == 70
    assert observed["asset_count"] == 20
    assert observed["token_configured"] is True


def test_quote_round_seconds_setting_has_default_and_minimum():
    source = (Path(__file__).resolve().parents[1] / "app" / "main.py").read_text(encoding="utf-8")
    assert "LONELY_WALLET_QUOTE_ROUND_SECONDS', 900, 300" in source
    assert "QUOTE_SOURCE_REVISIT_WINDOWS" not in source
    assert "_quote_rotation_max_wait_seconds" not in source
