"""Tests for the continuous weekday quote scheduler."""
from datetime import datetime
from zoneinfo import ZoneInfo
from app.quote_schedule import QUOTE_PROVIDER_SEQUENCE, scheduled_quote_slot

TZ = ZoneInfo("America/Sao_Paulo")


def test_quote_slots_follow_the_fixed_yahoo_brapi_sequence_throughout_the_day():
    expected = [
        ("00:00", "yahoo"),
        ("00:15", "brapi"),
        ("09:45", "brapi"),
        ("10:00", "yahoo"),
        ("10:15", "brapi"),
        ("17:45", "brapi"),
        ("18:00", "yahoo"),
        ("23:45", "brapi"),
    ]
    for clock, provider in expected:
        hour, minute = (int(part) for part in clock.split(":"))
        slot = scheduled_quote_slot(datetime(2026, 12, 18, hour, minute, tzinfo=TZ))
        assert slot and slot["provider"] == provider
    assert QUOTE_PROVIDER_SEQUENCE == ("yahoo", "brapi")


def test_quote_scheduler_has_no_10_to_18_time_lock_but_keeps_weekends_inactive():
    for hour, minute in ((0, 0), (6, 30), (9, 59), (18, 0), (23, 59)):
        assert scheduled_quote_slot(datetime(2026, 12, 18, hour, minute, tzinfo=TZ))
    assert scheduled_quote_slot(datetime(2026, 12, 19, 12, 0, tzinfo=TZ)) is None
    assert scheduled_quote_slot(datetime(2026, 12, 20, 12, 0, tzinfo=TZ)) is None


def test_quote_slots_are_aligned_to_wall_clock_not_worker_start_time():
    before = scheduled_quote_slot(datetime(2026, 12, 18, 2, 14, 59, tzinfo=TZ))
    after = scheduled_quote_slot(datetime(2026, 12, 18, 2, 15, 0, tzinfo=TZ))
    assert before["slot_id"] == "2026-12-18:08"
    assert after["slot_id"] == "2026-12-18:09"
    assert after["scheduled_at"] == "2026-12-18T02:15:00-03:00"


def test_last_weekday_slot_rolls_to_next_midnight_slot():
    last_slot = scheduled_quote_slot(datetime(2026, 12, 18, 23, 45, tzinfo=TZ))
    next_day = scheduled_quote_slot(datetime(2026, 12, 21, 0, 0, tzinfo=TZ))
    assert last_slot["slot_id"] == "2026-12-18:95"
    assert last_slot["provider"] == "brapi"
    assert next_day["slot_id"] == "2026-12-21:00"
    assert next_day["provider"] == "yahoo"
