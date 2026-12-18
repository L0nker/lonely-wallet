from datetime import datetime
from zoneinfo import ZoneInfo

from app.main import _quote_worker_scheduled_slot

TZ = ZoneInfo("America/Sao_Paulo")


def test_three_api_rotation_starts_at_ten_and_ends_before_eighteen():
    providers = ["yahoo", "brapi", "hgbrasil"]
    expected = {
        "10:00": "yahoo",
        "10:15": "brapi",
        "10:30": "hgbrasil",
        "10:45": "yahoo",
        "11:00": "brapi",
        "17:45": "brapi",
    }
    for clock, provider in expected.items():
        hour, minute = map(int, clock.split(":"))
        now = datetime(2026, 12, 18, hour, minute, tzinfo=TZ)
        slot = _quote_worker_scheduled_slot(now, providers=providers)
        assert slot["provider"] == provider


def test_schedule_is_inactive_outside_ten_to_eighteen():
    providers = ["yahoo", "brapi", "hgbrasil"]
    for hour, minute in ((9, 59), (18, 0), (20, 0)):
        now = datetime(2026, 12, 18, hour, minute, tzinfo=TZ)
        assert _quote_worker_scheduled_slot(now, providers=providers) is None


def test_schedule_keeps_slot_identity_stable_within_the_same_quarter_hour():
    providers = ["yahoo", "brapi", "hgbrasil"]
    first = _quote_worker_scheduled_slot(
        datetime(2026, 12, 18, 10, 16, tzinfo=TZ), providers=providers
    )
    second = _quote_worker_scheduled_slot(
        datetime(2026, 12, 18, 10, 29, 59, tzinfo=TZ), providers=providers
    )
    assert first == second
