"""Lifecycle tests for the process-wide quote worker lease."""
from __future__ import annotations

import logging
import threading

from app.quote_worker import QuoteWorker


class _WaitSequence:
    """Event-like wait stub: allow one heartbeat, then stop the loop."""
    def __init__(self):
        self.calls = 0

    def wait(self, _timeout):
        self.calls += 1
        return self.calls >= 2


class _Lease:
    def __init__(self):
        self.renewals = 0

    def renew(self):
        self.renewals += 1
        return True


def test_heartbeat_keeps_renewing_after_stop_until_owner_finishes(tmp_path):
    worker = QuoteWorker(
        tmp_path / "quotes.db",
        lambda: None,
        poll_interval_seconds=5,
        retry_interval_seconds=3,
        lease_seconds=45,
        heartbeat_interval_seconds=5,
        logger=logging.getLogger("test.quote-worker"),
    )
    worker._stop.set()
    stop_heartbeat = _WaitSequence()
    lease_lost = threading.Event()
    lease = _Lease()

    worker._heartbeat(lease, stop_heartbeat, lease_lost)

    # stop() only prevents another cycle. _run_as_owner signals
    # stop_heartbeat after the active cycle has returned and release is safe.
    assert lease.renewals == 1
    assert stop_heartbeat.calls == 2
    assert not lease_lost.is_set()


def test_heartbeat_stops_immediately_when_lease_is_lost(tmp_path):
    worker = QuoteWorker(
        tmp_path / "quotes.db",
        lambda: None,
        poll_interval_seconds=5,
        retry_interval_seconds=3,
        lease_seconds=45,
        heartbeat_interval_seconds=5,
        logger=logging.getLogger("test.quote-worker"),
    )

    class LostLease:
        def renew(self):
            return False

    class OneWait:
        def __init__(self):
            self.calls = 0

        def wait(self, _timeout):
            self.calls += 1
            return False

    wait = OneWait()
    lease_lost = threading.Event()
    worker._heartbeat(LostLease(), wait, lease_lost)
    assert lease_lost.is_set()
    assert wait.calls == 1
