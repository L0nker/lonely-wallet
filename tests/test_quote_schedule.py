"""Tests for the clean fixed-time quote scheduler."""
from datetime import datetime
from zoneinfo import ZoneInfo
from app.quote_schedule import QUOTE_PROVIDER_SEQUENCE, scheduled_quote_slot
TZ = ZoneInfo("America/Sao_Paulo")


def test_quote_slots_follow_the_fixed_yahoo_brapi_hg_sequence():
    expected = [("10:00", "yahoo"), ("10:15", "brapi"), ("10:30", "hgbrasil"),
                ("10:45", "yahoo"), ("11:00", "brapi"), ("11:15", "hgbrasil"),
                ("17:45", "brapi")]
    for clock, provider in expected:
        hour, minute = (int(part) for part in clock.split(":"))
        slot = scheduled_quote_slot(datetime(2026, 12, 18, hour, minute, tzinfo=TZ))
        assert slot and slot["provider"] == provider
    assert QUOTE_PROVIDER_SEQUENCE == ("yahoo", "brapi", "hgbrasil")


def test_quote_scheduler_is_inactive_outside_window_and_on_weekends():
    assert scheduled_quote_slot(datetime(2026, 12, 18, 9, 59, tzinfo=TZ)) is None
    assert scheduled_quote_slot(datetime(2026, 12, 18, 18, 0, tzinfo=TZ)) is None
    assert scheduled_quote_slot(datetime(2026, 12, 19, 10, 0, tzinfo=TZ)) is None


def test_quote_slots_are_aligned_to_wall_clock_not_worker_start_time():
    before = scheduled_quote_slot(datetime(2026, 12, 18, 10, 14, 59, tzinfo=TZ))
    after = scheduled_quote_slot(datetime(2026, 12, 18, 10, 15, 0, tzinfo=TZ))
    assert before["slot_id"] == "2026-12-18:00"
    assert after["slot_id"] == "2026-12-18:01"
    assert after["scheduled_at"] == "2026-12-18T10:15:00-03:00"
