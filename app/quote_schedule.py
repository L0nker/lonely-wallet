"""Clock-based quote provider schedule for the Lonely Wallet background worker."""
from __future__ import annotations
from datetime import datetime, timedelta
import os
from zoneinfo import ZoneInfo

QUOTE_TIMEZONE = ZoneInfo("America/Sao_Paulo")
QUOTE_PROVIDER_SEQUENCE = ("yahoo",)
try:
    QUOTE_INTERVAL_SECONDS = max(300, int(os.environ.get("LONELY_WALLET_QUOTE_ROUND_SECONDS", "1800")))
except (TypeError, ValueError, OverflowError):
    QUOTE_INTERVAL_SECONDS = 1800


def scheduled_quote_slot(now: datetime) -> dict[str, str] | None:
    """Return the current weekday slot, aligned to the configured interval, 24h/day."""
    if not isinstance(now, datetime):
        raise TypeError("now precisa ser datetime")
    local = now.replace(tzinfo=QUOTE_TIMEZONE) if now.tzinfo is None else now.astimezone(QUOTE_TIMEZONE)
    # Keep weekends inactive, but do not restrict weekday quotes to B3 trading hours.
    if local.weekday() >= 5:
        return None
    midnight = datetime.combine(local.date(), datetime.min.time(), tzinfo=QUOTE_TIMEZONE)
    seconds_since_midnight = (
        local.hour * 3600 + local.minute * 60 + local.second
    )
    slot_index = seconds_since_midnight // QUOTE_INTERVAL_SECONDS
    scheduled_at = midnight + timedelta(seconds=slot_index * QUOTE_INTERVAL_SECONDS)
    return {
        "slot_id": f"{local.date().isoformat()}:{slot_index:02d}",
        "provider": QUOTE_PROVIDER_SEQUENCE[slot_index % len(QUOTE_PROVIDER_SEQUENCE)],
        "scheduled_at": scheduled_at.isoformat(timespec="seconds"),
    }
