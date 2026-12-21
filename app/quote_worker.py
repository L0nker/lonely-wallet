"""Single-owner background scheduler for portfolio quote snapshots.

The scheduler is deliberately independent from Flask request workers. A SQLite
lease elects one process when Gunicorn has multiple workers or the Flask
reloader imports the application more than once.
"""
from __future__ import annotations

import logging
import os
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.quote_engine import SQLiteLease


class QuoteWorker:
    """Run one quote-cycle callback under a process-wide SQLite lease."""

    def __init__(
        self,
        lease_database_path: str | Path,
        cycle: Callable[[], Any],
        *,
        poll_interval_seconds: int = 15,
        retry_interval_seconds: int = 10,
        lease_seconds: int = 90,
        heartbeat_interval_seconds: int = 20,
        logger: logging.Logger | None = None,
    ) -> None:
        self.lease_database_path = str(lease_database_path)
        self.cycle = cycle
        self.poll_interval_seconds = max(5, int(poll_interval_seconds))
        self.retry_interval_seconds = max(3, int(retry_interval_seconds))
        self.lease_seconds = max(45, int(lease_seconds))
        self.heartbeat_interval_seconds = max(5, min(
            int(heartbeat_interval_seconds), self.lease_seconds // 3
        ))
        self.logger = logger or logging.getLogger("lonely_wallet.quote_worker")
        self._stop = threading.Event()
        self._start_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._owner = f"quote-worker-{os.getpid()}-{uuid.uuid4().hex}"

    @property
    def is_alive(self) -> bool:
        thread = self._thread
        return bool(thread and thread.is_alive())

    def start(self) -> bool:
        """Start the local supervisor once; process election happens in its thread."""
        with self._start_lock:
            if self.is_alive:
                return False
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="portfolio-quote-worker",
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, timeout: float = 3.0) -> None:
        self._stop.set()
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(max(0.0, float(timeout)))

    def _heartbeat(
        self,
        lease: SQLiteLease,
        stop_heartbeat: threading.Event,
        lease_lost: threading.Event,
    ) -> None:
        # The worker stop flag only prevents starting another cycle. The current
        # cycle may still be performing network/database work, so its lease must
        # remain alive until _run_as_owner finishes and signals stop_heartbeat.
        while not lease_lost.is_set() and not stop_heartbeat.wait(
            self.heartbeat_interval_seconds
        ):
            try:
                if not lease.renew():
                    lease_lost.set()
                    self.logger.error(
                        "O worker de cotações perdeu a lease SQLite; interrompendo este processo."
                    )
                    return
            except Exception:
                lease_lost.set()
                self.logger.exception(
                    "Não foi possível renovar a lease SQLite do worker de cotações."
                )
                return

    def _run_as_owner(self, lease: SQLiteLease) -> None:
        lease_lost = threading.Event()
        heartbeat_stop = threading.Event()
        heartbeat = threading.Thread(
            target=self._heartbeat,
            args=(lease, heartbeat_stop, lease_lost),
            name="portfolio-quote-lease-heartbeat",
            daemon=True,
        )
        heartbeat.start()
        self.logger.info(
            "Worker de cotações ativo (pid=%s; verificação a cada %ss).",
            os.getpid(),
            self.poll_interval_seconds,
        )
        try:
            while not self._stop.is_set() and not lease_lost.is_set():
                try:
                    self.cycle()
                except Exception:
                    self.logger.exception("Falha em um ciclo do worker de cotações.")
                if self._stop.wait(self.poll_interval_seconds):
                    break
        finally:
            heartbeat_stop.set()
            heartbeat.join(timeout=2)
            try:
                lease.release()
            except Exception:
                self.logger.exception("Não foi possível liberar a lease SQLite do worker.")

    def _run(self) -> None:
        lease = SQLiteLease(
            self.lease_database_path,
            lease_seconds=self.lease_seconds,
            owner=self._owner,
        )
        while not self._stop.is_set():
            try:
                if lease.acquire():
                    self._run_as_owner(lease)
                else:
                    self.logger.debug(
                        "Outro processo já possui a lease do worker de cotações."
                    )
            except Exception:
                self.logger.exception("Falha ao iniciar ou manter o worker de cotações.")
            if not self._stop.is_set():
                self._stop.wait(self.retry_interval_seconds)


__all__ = ["QuoteWorker"]
