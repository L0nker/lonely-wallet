"""Clock-based quote provider schedule for the Lonely Wallet background worker."""
from __future__ import annotations
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

QUOTE_TIMEZONE = ZoneInfo("America/Sao_Paulo")
QUOTE_PROVIDER_SEQUENCE = ("yahoo", "brapi", "hgbrasil")
QUOTE_START = time(10, 0)
QUOTE_END = time(18, 0)
QUOTE_INTERVAL_SECONDS = 15 * 60


def scheduled_quote_slot(now: datetime) -> dict[str, str] | None:
    """Return the current weekday slot, aligned to 10:00 and 15-minute boundaries."""
    if not isinstance(now, datetime):
        raise TypeError("now precisa ser datetime")
    local = now.replace(tzinfo=QUOTE_TIMEZONE) if now.tzinfo is None else now.astimezone(QUOTE_TIMEZONE)
    if local.weekday() >= 5:
        return None
    start = datetime.combine(local.date(), QUOTE_START, tzinfo=QUOTE_TIMEZONE)
    end = datetime.combine(local.date(), QUOTE_END, tzinfo=QUOTE_TIMEZONE)
    if local < start or local >= end:
        return None
    slot_index = int((local - start).total_seconds() // QUOTE_INTERVAL_SECONDS)
    scheduled_at = start + timedelta(seconds=slot_index * QUOTE_INTERVAL_SECONDS)
    return {"slot_id": f"{local.date().isoformat()}:{slot_index:02d}",
            "provider": QUOTE_PROVIDER_SEQUENCE[slot_index % len(QUOTE_PROVIDER_SEQUENCE)],
            "scheduled_at": scheduled_at.isoformat(timespec="seconds")}
