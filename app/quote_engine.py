"""SQLite-backed quote-worker primitives, intentionally independent of Flask."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time as clock_time, timezone
from math import isfinite
from pathlib import Path
import os
import json
import sqlite3
import threading
import time
from typing import Any, Callable, Iterable, Mapping
from zoneinfo import ZoneInfo

SAO_PAULO = ZoneInfo("America/Sao_Paulo")


def positive_price(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) and number > 0 else None


def parse_market_datetime(value: Any, tz: ZoneInfo = SAO_PAULO) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        parsed = value
    elif hasattr(value, "to_pydatetime"):
        try:
            parsed = value.to_pydatetime()
        except Exception:
            return None
    elif isinstance(value, (int, float)) and isfinite(float(value)):
        stamp = float(value)
        if stamp > 10_000_000_000:
            stamp /= 1000.0
        try:
            parsed = datetime.fromtimestamp(stamp, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    else:
        raw = str(value).strip()
        if len(raw) == 10:
            # Provedores de fechamento diário retornam apenas a data. Não deixe
            # fromisoformat converter esse valor para meia-noite: a referência
            # de mercado deve representar o fechamento da B3 às 17h55.
            try:
                parsed_date = date.fromisoformat(raw)
                parsed = datetime.combine(parsed_date, clock_time(17, 55), tzinfo=tz)
            except (TypeError, ValueError):
                return None
        else:
            try:
                parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except (TypeError, ValueError):
                try:
                    parsed_date = date.fromisoformat(raw[:10])
                    parsed = datetime.combine(parsed_date, clock_time(17, 55), tzinfo=tz)
                except (TypeError, ValueError):
                    return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def iso_market_datetime(value: Any) -> str | None:
    parsed = parse_market_datetime(value)
    return parsed.isoformat(timespec="seconds") if parsed else None


def quote_date_is_plausible(
    quoted_at: Any,
    now: datetime | None = None,
    max_age_seconds: int = 7 * 86400,
    future_tolerance_seconds: int = 600,
) -> bool:
    parsed = parse_market_datetime(quoted_at)
    if not parsed:
        return False
    current = (now or datetime.now(SAO_PAULO)).astimezone(SAO_PAULO)
    age = (current - parsed).total_seconds()
    return -max(0, future_tolerance_seconds) <= age <= max(1, max_age_seconds)


@dataclass(frozen=True)
class QuoteCandidate:
    ticker: str
    price: float
    currency: str
    source: str
    quoted_at: str
    fetched_at: str
    status: str = "fresh"
    change_percent: float | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ticker": self.ticker, "price": self.price, "currency": self.currency,
            "source": self.source, "quoted_at": self.quoted_at,
            "fetched_at": self.fetched_at, "status": self.status,
            "change_percent": self.change_percent,
        }


def make_quote_candidate(
    ticker: str, price: Any, currency: str, source: str, quoted_at: Any,
    fetched_at: Any = None, status: str = "fresh", change_percent: Any = None,
    now: datetime | None = None,
) -> QuoteCandidate | None:
    symbol = str(ticker or "").strip().upper()
    number = positive_price(price)
    quoted = parse_market_datetime(quoted_at)
    if not symbol or number is None or quoted is None or not quote_date_is_plausible(quoted, now):
        return None
    fetched = parse_market_datetime(fetched_at) if fetched_at is not None else None
    fetched = fetched or (now or datetime.now(SAO_PAULO))
    try:
        change = float(change_percent) if change_percent not in (None, "") else None
        if change is not None and not isfinite(change):
            change = None
    except (TypeError, ValueError, OverflowError):
        change = None
    if status not in ("fresh", "closing", "stale"):
        status = "fresh"
    return QuoteCandidate(
        symbol, number, str(currency or "BRL").upper(), str(source or ""),
        quoted.isoformat(timespec="seconds"),
        fetched.astimezone(SAO_PAULO).isoformat(timespec="seconds"),
        status, change,
    )


def _close_series(frame: Any, yahoo_symbol: str):
    if frame is None or getattr(frame, "empty", True):
        return None
    columns = getattr(frame, "columns", None)
    if columns is None:
        return None
    try:
        if getattr(columns, "nlevels", 1) > 1:
            for level in range(columns.nlevels):
                labels = {str(value).upper() for value in columns.get_level_values(level)}
                if yahoo_symbol.upper() not in labels:
                    continue
                selected = frame.xs(yahoo_symbol, axis=1, level=level, drop_level=True)
                if "Close" in selected.columns:
                    return selected["Close"]
                if "close" in selected.columns:
                    return selected["close"]
            return None
        if "Close" in columns:
            return frame["Close"]
        if "close" in columns:
            return frame["close"]
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return None


def yfinance_batch_candidates(
    frame: Any, symbols: Mapping[str, str], currency: str | Mapping[str, str],
    source: str = "Yahoo Finance (yfinance)", fetched_at: datetime | None = None,
    now: datetime | None = None,
) -> dict[str, QuoteCandidate]:
    results: dict[str, QuoteCandidate] = {}
    fetched = fetched_at or now or datetime.now(SAO_PAULO)
    for ticker, yahoo_symbol in symbols.items():
        series = _close_series(frame, yahoo_symbol)
        if series is None:
            continue
        try:
            observations = list(series.items())
        except Exception:
            continue
        for stamp, value in reversed(observations):
            ticker_currency = currency.get(ticker, "BRL") if isinstance(currency, Mapping) else currency
            candidate = make_quote_candidate(
                ticker, value, ticker_currency, source, stamp, fetched, now=now
            )
            if candidate:
                results[str(ticker).upper()] = candidate
                break
    return results


def coingecko_batch_candidates(
    payload: Mapping[str, Any], id_to_ticker: Mapping[str, str],
    fetched_at: datetime | None = None, now: datetime | None = None,
) -> dict[str, QuoteCandidate]:
    results: dict[str, QuoteCandidate] = {}
    fetched = fetched_at or now or datetime.now(SAO_PAULO)
    for coin_id, ticker in id_to_ticker.items():
        row = payload.get(coin_id) if isinstance(payload, Mapping) else None
        if not isinstance(row, Mapping):
            continue
        candidate = make_quote_candidate(
            ticker, row.get("brl"), "BRL", "CoinGecko",
            row.get("last_updated_at") or row.get("last_updated"),
            fetched, now=now,
        )
        if candidate:
            results[str(ticker).upper()] = candidate
    return results


def ensure_quotes_schema(connection: sqlite3.Connection) -> None:
    """Create the canonical quote table without replacing existing portfolio caches."""
    connection.execute(
        """CREATE TABLE IF NOT EXISTS quotes(
             ticker TEXT PRIMARY KEY,
             price REAL NOT NULL,
             currency TEXT NOT NULL DEFAULT 'BRL',
             source TEXT NOT NULL DEFAULT '',
             quoted_at TEXT NOT NULL,
             fetched_at TEXT NOT NULL,
             status TEXT NOT NULL DEFAULT 'fresh'
               CHECK(status IN ('fresh','closing','stale')),
             change_percent REAL,
             payload_json TEXT NOT NULL DEFAULT '{}'
           )"""
    )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_quotes_quoted_at ON quotes(quoted_at DESC)"
    )
    connection.commit()


def load_quote(connection: sqlite3.Connection, ticker: str) -> dict[str, Any]:
    """Load the last valid canonical quote, preserving the frontend's legacy fields."""
    symbol = str(ticker or "").strip().upper()
    if not symbol:
        return {}
    connection.row_factory = sqlite3.Row
    row = connection.execute(
        "SELECT ticker,price,currency,source,quoted_at,fetched_at,status,change_percent,payload_json "
        "FROM quotes WHERE ticker=?",
        (symbol,),
    ).fetchone()
    if not row:
        return {}
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except (TypeError, ValueError):
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    payload.update({
        "regularMarketPrice": float(row["price"]),
        "currency": str(row["currency"] or "BRL"),
        "quoteProvider": str(row["source"] or "Provedor de cotação"),
        "quoteLastUpdated": str(row["quoted_at"]),
        "quoteTimestampUnavailable": False,
        "quoteFetchedAt": str(row["fetched_at"]),
        "quoteIsStale": str(row["status"]) in ("stale", "closing"),
    })
    if row["change_percent"] is not None:
        payload["regularMarketChangePercent"] = float(row["change_percent"])
    return payload


def upsert_quote(connection: sqlite3.Connection, candidate: QuoteCandidate | Mapping[str, Any]) -> bool:
    """Store a newer, valid market quote and its compatible frontend payload."""
    record = candidate.as_dict() if isinstance(candidate, QuoteCandidate) else dict(candidate)
    symbol = str(record.get("ticker") or "").strip().upper()
    price = positive_price(record.get("price") or record.get("regularMarketPrice"))
    quoted_at = iso_market_datetime(record.get("quoted_at") or record.get("quoteLastUpdated"))
    fetched_at = iso_market_datetime(record.get("fetched_at") or record.get("quoteFetchedAt"))
    if not symbol or price is None or not quoted_at or not fetched_at:
        return False

    # Repeat the future-timestamp guard at the persistence boundary. Most callers
    # create candidates through make_quote_candidate(), but migrations and other
    # internal callers can pass mappings or instantiate QuoteCandidate directly.
    quoted_moment = parse_market_datetime(quoted_at)
    now = datetime.now(SAO_PAULO)
    if quoted_moment is None or (quoted_moment - now).total_seconds() > 600:
        return False
    quoted_at = quoted_moment.isoformat(timespec="seconds")

    currency = str(record.get("currency") or "BRL").upper()
    source = str(record.get("source") or record.get("quoteProvider") or "")
    status = record.get("status")
    if status not in ("fresh", "closing", "stale"):
        status = "stale" if record.get("quoteIsStale") else "fresh"
    change = record.get("change_percent", record.get("regularMarketChangePercent"))
    try:
        change = float(change) if change not in (None, "") else None
        if change is not None and not isfinite(change):
            change = None
    except (TypeError, ValueError, OverflowError):
        change = None

    supplied_payload = record.get("payload")
    if isinstance(supplied_payload, Mapping):
        payload = dict(supplied_payload)
    else:
        excluded = {
            "ticker", "price", "currency", "source", "quoted_at", "fetched_at",
            "status", "change_percent", "payload",
        }
        payload = {key: value for key, value in record.items() if key not in excluded}
    payload.update({
        "regularMarketPrice": price,
        "currency": currency,
        "quoteProvider": source,
        "quoteLastUpdated": quoted_at,
        "quoteTimestampUnavailable": False,
        "quoteFetchedAt": fetched_at,
        "quoteIsStale": status in ("stale", "closing"),
    })
    if change is not None:
        payload["regularMarketChangePercent"] = change
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    try:
        connection.execute("BEGIN IMMEDIATE")
        current = connection.execute(
            "SELECT quoted_at FROM quotes WHERE ticker=?",
            (symbol,),
        ).fetchone()
        current_at = iso_market_datetime(current[0]) if current and current[0] else None
        current_moment = parse_market_datetime(current_at) if current_at else None
        current_is_future = bool(
            current_moment and (current_moment - now).total_seconds() > 600
        )
        if current_at and not current_is_future and current_at >= quoted_at:
            connection.rollback()
            return False
        connection.execute(
            """INSERT INTO quotes(
                 ticker,price,currency,source,quoted_at,fetched_at,status,change_percent,payload_json
               ) VALUES(?,?,?,?,?,?,?,?,?)
               ON CONFLICT(ticker) DO UPDATE SET
                 price=excluded.price,
                 currency=excluded.currency,
                 source=excluded.source,
                 quoted_at=excluded.quoted_at,
                 fetched_at=excluded.fetched_at,
                 status=excluded.status,
                 change_percent=excluded.change_percent,
                 payload_json=excluded.payload_json""",
            (symbol, price, currency, source, quoted_at, fetched_at, status, change, encoded),
        )
        connection.commit()
        return True
    except Exception:
        connection.rollback()
        raise

def mark_quotes_stale(
    connection: sqlite3.Connection,
    tickers: Iterable[str],
    expected_quoted_at: Any = None,
) -> int:
    """Mark only the quote snapshot that the caller inspected as stale.

    When a refresh raced with this call, a newer quote timestamp is preserved.
    Omitting the expected timestamp keeps the legacy bulk-marking behavior.
    """
    symbols = sorted({str(t).strip().upper() for t in tickers if str(t).strip()})
    if not symbols:
        return 0
    marks = ",".join("?" for _ in symbols)
    sql = f"UPDATE quotes SET status='stale' WHERE ticker IN ({marks}) AND status<>'stale'"
    params: tuple[Any, ...] = tuple(symbols)
    if expected_quoted_at is not None:
        expected = iso_market_datetime(expected_quoted_at)
        if not expected:
            return 0
        sql += " AND quoted_at=?"
        params = (*params, expected)
    cursor = connection.execute(sql, params)
    connection.commit()
    return max(0, int(cursor.rowcount or 0))


def failed_tickers(tickers: Iterable[str], candidates: Mapping[str, Any]) -> list[str]:
    available = set()
    for ticker, item in candidates.items():
        raw = item.price if isinstance(item, QuoteCandidate) else item.get("price")
        if positive_price(raw) is not None:
            available.add(str(ticker).upper())
    return [str(t).upper() for t in tickers if str(t).upper() not in available]


def run_fallback_stages(
    tickers: Iterable[str],
    stages: Iterable[tuple[str, Callable[[list[str]], Mapping[str, Any]]]],
    initial: Mapping[str, Any] | None = None,
):
    candidates = dict(initial or {})
    errors = []
    remaining = list(dict.fromkeys(str(t).strip().upper() for t in tickers if str(t).strip()))
    remaining = failed_tickers(remaining, candidates)
    for provider, fetch in stages:
        if not remaining:
            break
        requested = list(remaining)
        try:
            found = dict(fetch(requested) or {})
            for ticker, candidate in found.items():
                raw = candidate.price if isinstance(candidate, QuoteCandidate) else candidate.get("price")
                if str(ticker).upper() in requested and positive_price(raw) is not None:
                    candidates[str(ticker).upper()] = candidate
        except Exception as exc:
            errors.append({"provider": provider, "error": str(exc)[:180], "tickers": requested[:20]})
        remaining = failed_tickers(requested, candidates)
    return candidates, remaining, errors


class TokenBucket:
    def __init__(self, rate_per_second: float = 1.0, capacity: float = 1.0):
        self.rate = max(0.001, float(rate_per_second))
        self.capacity = max(1.0, float(capacity))
        self.tokens = self.capacity
        self.updated = time.monotonic()
        self.lock = threading.Lock()

    def acquire(self):
        while True:
            with self.lock:
                now = time.monotonic()
                self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
                self.updated = now
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                delay = (1.0 - self.tokens) / self.rate
            time.sleep(min(max(delay, 0.01), 1.0))


class SQLiteLease:
    def __init__(self, database_path: str | Path, lease_seconds: int = 60, owner: str = ""):
        self.database_path = str(database_path)
        self.lease_seconds = max(15, int(lease_seconds))
        self.owner = owner or f"pid-{os.getpid()}-{id(self)}"

    def _connect(self):
        connection = sqlite3.connect(self.database_path, timeout=15)
        connection.execute("PRAGMA busy_timeout=15000")
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def acquire(self, now: float | None = None) -> bool:
        current = float(now if now is not None else time.time())
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """CREATE TABLE IF NOT EXISTS quote_worker_lease(
                     id INTEGER PRIMARY KEY CHECK(id=1),owner TEXT NOT NULL DEFAULT '',
                     lease_until REAL NOT NULL DEFAULT 0,heartbeat_at REAL NOT NULL DEFAULT 0
                   )"""
            )
            row = connection.execute(
                "SELECT owner,lease_until FROM quote_worker_lease WHERE id=1"
            ).fetchone()
            if row and float(row[1] or 0) > current and str(row[0]) != self.owner:
                connection.rollback()
                return False
            connection.execute(
                """INSERT INTO quote_worker_lease(id,owner,lease_until,heartbeat_at)
                   VALUES(1,?,?,?) ON CONFLICT(id) DO UPDATE SET owner=excluded.owner,
                   lease_until=excluded.lease_until,heartbeat_at=excluded.heartbeat_at""",
                (self.owner, current + self.lease_seconds, current),
            )
            connection.commit()
            return True
        finally:
            connection.close()

    def renew(self, now: float | None = None) -> bool:
        current = float(now if now is not None else time.time())
        connection = self._connect()
        try:
            cursor = connection.execute(
                "UPDATE quote_worker_lease SET lease_until=?,heartbeat_at=? WHERE id=1 AND owner=?",
                (current + self.lease_seconds, current, self.owner),
            )
            connection.commit()
            return cursor.rowcount == 1
        finally:
            connection.close()

    def release(self):
        connection = self._connect()
        try:
            # Clear the owner as well as the expiry. A heartbeat already waiting
            # on SQLite must not be able to renew a lease after release completes.
            connection.execute(
                "UPDATE quote_worker_lease SET owner='',lease_until=0,heartbeat_at=0 "
                "WHERE id=1 AND owner=?",
                (self.owner,),
            )
            connection.commit()
        finally:
            connection.close()


def b3_session_window(now: datetime | None = None) -> dict[str, Any]:
    current = (now or datetime.now(SAO_PAULO)).astimezone(SAO_PAULO)
    try:
        import pandas_market_calendars as market_calendars

        calendar = market_calendars.get_calendar("BVMF")
        schedule = calendar.schedule(
            start_date=current.date().isoformat(), end_date=current.date().isoformat()
        )
        if schedule is None or schedule.empty:
            return {"is_session": False, "is_open": False, "open": None, "close": None}
        row = schedule.iloc[0]
        market_open = parse_market_datetime(row["market_open"])
        market_close = parse_market_datetime(row["market_close"])
        if not market_open or not market_close:
            return {"is_session": False, "is_open": False, "open": None, "close": None}
        return {
            "is_session": True, "is_open": market_open <= current <= market_close,
            "open": market_open, "close": market_close,
        }
    except Exception:
        if current.weekday() >= 5:
            return {"is_session": False, "is_open": False, "open": None, "close": None}
        market_open = datetime.combine(current.date(), clock_time(10, 0), tzinfo=SAO_PAULO)
        market_close = datetime.combine(current.date(), clock_time(17, 55), tzinfo=SAO_PAULO)
        return {
            "is_session": True, "is_open": market_open <= current <= market_close,
            "open": market_open, "close": market_close,
        }



def us_market_session_window(now: datetime | None = None) -> dict[str, Any]:
    """Return the NYSE regular trading session, expressed in São Paulo time."""
    current = (now or datetime.now(SAO_PAULO)).astimezone(SAO_PAULO)
    try:
        import pandas_market_calendars as market_calendars

        calendar = market_calendars.get_calendar("NYSE")
        schedule = calendar.schedule(
            start_date=current.date().isoformat(),
            end_date=current.date().isoformat(),
        )
        if schedule is None or schedule.empty:
            return {"is_session": False, "is_open": False, "open": None, "close": None}
        row = schedule.iloc[0]
        market_open = parse_market_datetime(row["market_open"])
        market_close = parse_market_datetime(row["market_close"])
        if not market_open or not market_close:
            return {"is_session": False, "is_open": False, "open": None, "close": None}
        return {
            "is_session": True,
            "is_open": market_open <= current <= market_close,
            "open": market_open,
            "close": market_close,
        }
    except Exception:
        eastern = current.astimezone(ZoneInfo("America/New_York"))
        if eastern.weekday() >= 5:
            return {"is_session": False, "is_open": False, "open": None, "close": None}
        market_open = datetime.combine(
            eastern.date(), clock_time(9, 30), tzinfo=eastern.tzinfo
        ).astimezone(SAO_PAULO)
        market_close = datetime.combine(
            eastern.date(), clock_time(16, 0), tzinfo=eastern.tzinfo
        ).astimezone(SAO_PAULO)
        return {
            "is_session": True,
            "is_open": market_open <= current <= market_close,
            "open": market_open,
            "close": market_close,
        }


def ensure_quote_cycle_metrics_schema(connection: sqlite3.Connection) -> None:
    """Create additive telemetry tables without touching quote or wallet data."""
    connection.execute(
        """CREATE TABLE IF NOT EXISTS quote_cycle_metrics(
             cycle_id TEXT PRIMARY KEY,
             started_at TEXT NOT NULL,
             completed_at TEXT NOT NULL,
             duration_ms REAL NOT NULL,
             asset_count INTEGER NOT NULL DEFAULT 0,
             updated_count INTEGER NOT NULL DEFAULT 0,
             failed_count INTEGER NOT NULL DEFAULT 0,
             result_json TEXT NOT NULL DEFAULT '{}'
           )"""
    )
    connection.execute(
        """CREATE INDEX IF NOT EXISTS idx_quote_cycle_metrics_completed
           ON quote_cycle_metrics(completed_at DESC)"""
    )
    connection.execute(
        """CREATE TABLE IF NOT EXISTS quote_provider_metrics(
             cycle_id TEXT NOT NULL,
             provider TEXT NOT NULL,
             duration_ms REAL NOT NULL DEFAULT 0,
             attempts INTEGER NOT NULL DEFAULT 0,
             success_count INTEGER NOT NULL DEFAULT 0,
             failed_count INTEGER NOT NULL DEFAULT 0,
             skipped_count INTEGER NOT NULL DEFAULT 0,
             PRIMARY KEY(cycle_id, provider)
           )"""
    )
    connection.execute(
        """CREATE INDEX IF NOT EXISTS idx_quote_provider_metrics_provider
           ON quote_provider_metrics(provider, cycle_id)"""
    )
    connection.commit()


def store_quote_cycle_metrics(
    connection: sqlite3.Connection,
    cycle: Mapping[str, Any],
    providers: Mapping[str, Mapping[str, Any]],
) -> None:
    """Persist one cycle and its provider timings in the active wallet database."""
    ensure_quote_cycle_metrics_schema(connection)
    cycle_id = str(cycle.get("cycle_id") or "").strip()
    started_at = iso_market_datetime(cycle.get("started_at"))
    completed_at = iso_market_datetime(cycle.get("completed_at"))
    if not cycle_id or not started_at or not completed_at:
        raise ValueError("Cycle id and valid timestamps are required for quote telemetry.")
    result = cycle.get("result") if isinstance(cycle.get("result"), Mapping) else {}
    connection.execute(
        """INSERT INTO quote_cycle_metrics(
             cycle_id,started_at,completed_at,duration_ms,asset_count,
             updated_count,failed_count,result_json
           ) VALUES(?,?,?,?,?,?,?,?)
           ON CONFLICT(cycle_id) DO UPDATE SET
             completed_at=excluded.completed_at,
             duration_ms=excluded.duration_ms,
             asset_count=excluded.asset_count,
             updated_count=excluded.updated_count,
             failed_count=excluded.failed_count,
             result_json=excluded.result_json""",
        (
            cycle_id,
            started_at,
            completed_at,
            max(0.0, float(cycle.get("duration_ms") or 0)),
            max(0, int(cycle.get("asset_count") or 0)),
            max(0, int(cycle.get("updated_count") or 0)),
            max(0, int(cycle.get("failed_count") or 0)),
            json.dumps(dict(result), ensure_ascii=False, separators=(",", ":"), default=str, allow_nan=False),
        ),
    )
    for provider, metric in providers.items():
        if not isinstance(metric, Mapping):
            continue
        connection.execute(
            """INSERT INTO quote_provider_metrics(
                 cycle_id,provider,duration_ms,attempts,success_count,failed_count,skipped_count
               ) VALUES(?,?,?,?,?,?,?)
               ON CONFLICT(cycle_id,provider) DO UPDATE SET
                 duration_ms=excluded.duration_ms,
                 attempts=excluded.attempts,
                 success_count=excluded.success_count,
                 failed_count=excluded.failed_count,
                 skipped_count=excluded.skipped_count""",
            (
                cycle_id,
                str(provider),
                max(0.0, float(metric.get("duration_ms") or 0)),
                max(0, int(metric.get("attempts") or 0)),
                max(0, int(metric.get("success_count") or 0)),
                max(0, int(metric.get("failed_count") or 0)),
                max(0, int(metric.get("skipped_count") or 0)),
            ),
        )
    connection.commit()
