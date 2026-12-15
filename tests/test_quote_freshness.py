"""Quote freshness must use the provider timestamp, not the time our server fetched it."""
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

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
    assert wallet._quote_source_age_seconds({"quoteLastUpdated": recent}, now) == 300
    assert wallet._quote_is_fresh_for_market({"quoteLastUpdated": recent}, now)
    assert not wallet._quote_is_fresh_for_market({"quoteLastUpdated": old}, now)
    assert not wallet._quote_is_fresh_for_market({"quoteLastUpdated": "2026-12-15"}, now)
    assert not wallet._quote_is_fresh_for_market(
        {"quoteLastUpdated": recent, "quoteIsStale": True}, now
    )


def test_market_quote_cache_is_five_minutes_during_b3_session():
    cache_policy = MAIN[
        MAIN.index("def _brapi_market_cache_ttl():"):
        MAIN.index("def _brapi_get(", MAIN.index("def _brapi_market_cache_ttl():"))
    ]
    assert "return 5 * 60" in cache_policy
    assert "return 30 * 60" not in cache_policy
    assert "QUOTE_FRESHNESS_MAX_AGE_SECONDS = 10 * 60" in MAIN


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
    assert "horário não informado" in i10


def test_portfolio_exposes_source_fetch_time_and_tooltip_distinguishes_it_from_trade_time():
    assert "'cotacao_ultima_consulta':quote.get('quoteFetchedAt')" in MAIN
    assert "Horário da cotação não informado pela fonte" in HTML
    assert "Último pregão informado pela fonte" in HTML
    assert "Horário da cotação informado pela fonte" in HTML
