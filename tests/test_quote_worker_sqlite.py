from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from app.quote_engine import (
    QuoteCandidate,
    SQLiteLease,
    ensure_quotes_schema,
    load_quote,
    mark_quotes_stale,
    parse_market_datetime,
    upsert_quote,
    yfinance_batch_candidates,
)


TZ = ZoneInfo("America/Sao_Paulo")


def _candidate(ticker: str, price: float, quoted_at: datetime, fetched_at: datetime):
    return QuoteCandidate(
        ticker=ticker,
        price=price,
        currency="BRL",
        source="Yahoo Finance (yfinance)",
        quoted_at=quoted_at.isoformat(timespec="seconds"),
        fetched_at=fetched_at.isoformat(timespec="seconds"),
        status="fresh",
        change_percent=1.25,
    )


def test_date_only_market_timestamp_uses_b3_closing_time():
    parsed = parse_market_datetime("2026-12-15")
    assert parsed == datetime(2026, 12, 15, 17, 55, tzinfo=TZ)
    assert parsed.isoformat(timespec="seconds") == "2026-12-15T17:55:00-03:00"


def test_quote_table_round_trip_and_frontend_payload(tmp_path):
    database = tmp_path / "ativos.db"
    connection = sqlite3.connect(database, timeout=15)
    connection.execute("PRAGMA busy_timeout=15000")
    connection.execute("PRAGMA journal_mode=WAL")
    ensure_quotes_schema(connection)
    now = datetime.now(TZ).replace(microsecond=0)

    assert upsert_quote(
        connection,
        _candidate("PETR4", 38.25, now - timedelta(minutes=1), now),
    )
    quote = load_quote(connection, "PETR4")

    assert quote["regularMarketPrice"] == 38.25
    assert quote["currency"] == "BRL"
    assert quote["quoteProvider"] == "Yahoo Finance (yfinance)"
    assert quote["quoteLastUpdated"] == (now - timedelta(minutes=1)).isoformat()
    assert quote["quoteFetchedAt"] == now.isoformat()
    assert quote["quoteIsStale"] is False
    assert quote["regularMarketChangePercent"] == 1.25

    connection.close()


def test_quote_upsert_never_replaces_a_newer_market_timestamp(tmp_path):
    connection = sqlite3.connect(tmp_path / "quotes.db", timeout=15)
    ensure_quotes_schema(connection)
    now = datetime.now(TZ).replace(microsecond=0)

    assert upsert_quote(
        connection,
        _candidate("VALE3", 61.0, now - timedelta(minutes=1), now),
    )
    assert not upsert_quote(
        connection,
        _candidate("VALE3", 59.0, now - timedelta(minutes=4), now),
    )
    assert load_quote(connection, "VALE3")["regularMarketPrice"] == 61.0

    assert upsert_quote(
        connection,
        _candidate("VALE3", 62.0, now, now),
    )
    assert load_quote(connection, "VALE3")["regularMarketPrice"] == 62.0

    connection.close()


def test_upsert_rejects_quote_timestamp_far_in_the_future(tmp_path):
    connection = sqlite3.connect(tmp_path / "future-quotes.db", timeout=15)
    ensure_quotes_schema(connection)
    now = datetime.now(TZ).replace(microsecond=0)
    future = now + timedelta(hours=2)

    assert not upsert_quote(
        connection,
        _candidate("FUTR3", 99.0, future, now),
    )
    assert load_quote(connection, "FUTR3") == {}
    connection.close()


def test_valid_quote_replaces_a_corrupted_future_canonical_timestamp(tmp_path):
    connection = sqlite3.connect(tmp_path / "future-canonical.db", timeout=15)
    ensure_quotes_schema(connection)
    now = datetime.now(TZ).replace(microsecond=0)
    future = now + timedelta(days=45)
    connection.execute(
        """INSERT INTO quotes(
             ticker,price,currency,source,quoted_at,fetched_at,status,
             change_percent,payload_json
           ) VALUES(?,?,?,?,?,?,?,?,?)""",
        ("FUTR3", 999.0, "BRL", "legacy cache", future.isoformat(),
         now.isoformat(), "fresh", None, "{}"),
    )
    connection.commit()

    assert upsert_quote(
        connection,
        _candidate("FUTR3", 42.0, now - timedelta(minutes=1), now),
    )
    quote = load_quote(connection, "FUTR3")
    assert quote["regularMarketPrice"] == 42.0
    assert quote["quoteLastUpdated"] == (now - timedelta(minutes=1)).isoformat()
    connection.close()


def test_failed_refresh_can_mark_quote_stale_without_erasing_price(tmp_path):
    connection = sqlite3.connect(tmp_path / "quotes.db", timeout=15)
    ensure_quotes_schema(connection)
    now = datetime.now(TZ).replace(microsecond=0)
    upsert_quote(connection, _candidate("ITUB4", 34.50, now, now))

    assert mark_quotes_stale(connection, ["ITUB4"]) == 1
    quote = load_quote(connection, "ITUB4")
    assert quote["regularMarketPrice"] == 34.50
    assert quote["quoteIsStale"] is True

    connection.close()


def test_sqlite_lease_allows_only_one_process_owner(tmp_path):
    database = tmp_path / "users.db"
    first = SQLiteLease(database, lease_seconds=90, owner="gunicorn-worker-1")
    second = SQLiteLease(database, lease_seconds=90, owner="gunicorn-worker-2")

    assert first.acquire(now=1_000)
    assert not second.acquire(now=1_001)
    assert first.renew(now=1_010)
    first.release()
    assert second.acquire(now=1_011)
    second.release()


def test_yfinance_batch_handles_multiple_tickers_and_per_asset_currency():
    now = datetime.now(TZ).replace(microsecond=0)
    index = [now - timedelta(minutes=2), now - timedelta(minutes=1)]
    columns = pd.MultiIndex.from_tuples(
        [
            ("Close", "PETR4.SA"),
            ("Close", "AAPL"),
        ]
    )
    frame = pd.DataFrame(
        [
            [38.10, 210.00],
            [38.25, 212.50],
        ],
        index=index,
        columns=columns,
    )

    candidates = yfinance_batch_candidates(
        frame,
        {"PETR4": "PETR4.SA", "AAPL": "AAPL"},
        currency={"PETR4": "BRL", "AAPL": "USD"},
        fetched_at=now,
        now=now,
    )

    assert set(candidates) == {"PETR4", "AAPL"}
    assert candidates["PETR4"].price == 38.25
    assert candidates["PETR4"].currency == "BRL"
    assert candidates["AAPL"].price == 212.50
    assert candidates["AAPL"].currency == "USD"

def test_browser_dashboard_refresh_does_not_launch_a_background_quote_request():
    root = Path(__file__).resolve().parents[1]
    template = (root / "app" / "templates" / "index.html").read_text(encoding="utf-8")
    main = (root / "app" / "main.py").read_text(encoding="utf-8")
    refresh = template[
        template.index("async function refresh(){"):
        template.index("function categoryKeyFromName")
    ]

    assert "api('/api/dashboard'" in refresh
    assert "refreshDashboardInBackground(" not in refresh
    assert "_quote_page_refresh_due" not in main
    assert "full_refresh = not cached_snapshot" in main




def test_released_lease_cannot_be_renewed_by_previous_owner(tmp_path):
    database = tmp_path / "lease-release.db"
    first = SQLiteLease(database, lease_seconds=90, owner="old-owner")
    second = SQLiteLease(database, lease_seconds=90, owner="new-owner")

    assert first.acquire(now=10_000)
    first.release()

    connection = sqlite3.connect(database, timeout=15)
    owner, lease_until = connection.execute(
        "SELECT owner,lease_until FROM quote_worker_lease WHERE id=1"
    ).fetchone()
    connection.close()
    assert owner == ""
    assert lease_until == 0
    assert not first.renew(now=10_001)
    assert second.acquire(now=10_001)
    second.release()



def test_stale_mark_does_not_override_a_newer_quote_written_after_the_read(tmp_path):
    connection = sqlite3.connect(tmp_path / "quotes-race.db", timeout=15)
    ensure_quotes_schema(connection)
    observed_at = datetime(2026, 12, 21, 10, 0, tzinfo=TZ)
    newer_at = observed_at + timedelta(minutes=1)
    assert upsert_quote(connection, _candidate("PETR4", 35.0, observed_at, observed_at))
    observed = load_quote(connection, "PETR4")

    assert upsert_quote(connection, _candidate("PETR4", 36.0, newer_at, newer_at))
    assert mark_quotes_stale(
        connection, ["PETR4"], expected_quoted_at=observed["quoteLastUpdated"]
    ) == 0
    current = load_quote(connection, "PETR4")
    assert current["regularMarketPrice"] == 36.0
    assert current["quoteIsStale"] is False

    assert mark_quotes_stale(
        connection, ["PETR4"], expected_quoted_at=current["quoteLastUpdated"]
    ) == 1
    assert load_quote(connection, "PETR4")["quoteIsStale"] is True
    connection.close()



def test_closing_quote_is_marked_stale_in_the_persisted_payload(tmp_path):
    connection = sqlite3.connect(tmp_path / "closing-quotes.db", timeout=15)
    ensure_quotes_schema(connection)
    now = datetime.now(TZ).replace(microsecond=0)
    candidate = QuoteCandidate(
        ticker="PETR4",
        price=35.25,
        currency="BRL",
        source="Yahoo Finance (yfinance)",
        quoted_at=now.isoformat(timespec="seconds"),
        fetched_at=now.isoformat(timespec="seconds"),
        status="closing",
        change_percent=0.5,
    )

    assert upsert_quote(connection, candidate)
    persisted = connection.execute(
        "SELECT payload_json FROM quotes WHERE ticker=?",
        ("PETR4",),
    ).fetchone()
    assert persisted is not None
    assert json.loads(persisted[0])["quoteIsStale"] is True
    assert load_quote(connection, "PETR4")["quoteIsStale"] is True
    connection.close()
