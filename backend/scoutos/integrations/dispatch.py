"""One background worker for everything ScoutOS sends to other services."""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable

import httpx

log = logging.getLogger(__name__)
ATTEMPTS = 3


class DeliveryError(RuntimeError):
    """The other service refused. The message is safe to show and never contains a URL."""


def deliver(http: httpx.Client, name: str, method: str, url: str, sleep: Callable[[float], None] = time.sleep, **kw):
    """Send with retries on rate limits and server errors."""
    problem = ""
    for attempt in range(ATTEMPTS):
        try:
            response = http.request(method, url, **kw)
        except httpx.HTTPError as exc:
            problem = f"{name} is unreachable ({type(exc).__name__})"
        else:
            if response.status_code < 300:
                return response
            problem = f"{name} returned {response.status_code}"
            if response.status_code != 429 and response.status_code < 500:
                break
        if attempt < ATTEMPTS - 1:
            sleep(2.0**attempt)
    raise DeliveryError(problem)


class Dispatcher:
    """Runs jobs in order on one thread, so a slow service never blocks scouting or a request."""

    def __init__(self) -> None:
        self._queue: queue.Queue[Callable[[], None] | None] = queue.Queue(maxsize=1000)
        self._thread = threading.Thread(target=self._run, name="dispatch", daemon=True)
        self._thread.start()

    def submit(self, job: Callable[[], None]) -> None:
        try:
            self._queue.put_nowait(job)
        except queue.Full:
            log.error("Dropped a notification because the outbound queue is full")

    def drain(self) -> None:
        self._queue.join()

    def stop(self, timeout: float = 5.0) -> None:
        self._queue.put(None)
        self._thread.join(timeout)

    def _run(self) -> None:
        while (job := self._queue.get()) is not None:
            try:
                job()
            except Exception:
                log.exception("Outbound job failed")
            finally:
                self._queue.task_done()
        self._queue.task_done()
