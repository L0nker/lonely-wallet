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
        MAIN.index("def cotacao(ticker, force_refresh=False):"):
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


def test_investidor10_is_a_timestamp_unverified_last_resort_not_a_fresh_quote():
    fallback = MAIN[
        MAIN.index("def _fallback_market_quote(ticker):"):
        MAIN.index("def _load_sgs_cache_from_disk(", MAIN.index("def _fallback_market_quote(ticker):"))
    ]
    i10 = MAIN[
        MAIN.index("def _investidor10_market_quote(ticker):"):
        MAIN.index("def _fallback_market_quote(ticker):")
    ]
    assert "investidor10_candidate = _investidor10_market_quote(ticker)" in fallback
    assert "parse_favorite_asset_quote" in i10
    assert "'quoteLastUpdated': None" in i10
    assert "'quoteIsStale': True" in i10
    assert "'quoteTimestampUnavailable': True" in i10
    assert "horário não informado" in i10
    assert "quoteTimestampUnavailable" in MAIN


def test_portfolio_exposes_source_fetch_time_and_tooltip_distinguishes_it_from_trade_time():
    assert "'cotacao_ultima_consulta':(pluggy_position['snapshot_at'] if snapshot_balance_used and pluggy_position else quote.get('quoteFetchedAt'))" in MAIN
    assert "'cotacao_horario_nao_informado':('sim' if quote.get('quoteTimestampUnavailable') else 'nao')" in MAIN
    assert "timestampUnknown==='sim'" in HTML
    assert "return `Atualizado: ${dateText} às ${timeText}`" in HTML
    assert "Horário da cotação não informado pela fonte" not in HTML
    assert "Último pregão informado pela fonte" not in HTML
    assert "Horário da cotação informado pela fonte" not in HTML
