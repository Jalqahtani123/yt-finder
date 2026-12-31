"""In-process event bus: threads publish, SSE clients and sync listeners consume."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections import defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

HEARTBEAT_SECONDS = 15.0
Listener = Callable[["Event"], None]


@dataclass(frozen=True)
class Event:
    type: str
    workspace_id: int | None
    data: dict[str, Any] = field(default_factory=dict)

    def encode(self) -> str:
        return f"event: {self.type}\ndata: {json.dumps(self.data, default=str)}\n\n"


@dataclass(eq=False)
class _Subscriber:
    workspace_id: int
    loop: asyncio.AbstractEventLoop
    queue: asyncio.Queue[Event]


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[_Subscriber] = set()
        self._listeners: dict[str, list[Listener]] = defaultdict(list)
        self._lock = threading.Lock()

    @property
    def subscriber_count(self) -> int:
        return len(self._subscribers)

    def on(self, event_type: str, listener: Listener) -> None:
        self._listeners[event_type].append(listener)

    def publish(self, event: Event) -> None:
        with self._lock:
            targets = [s for s in self._subscribers if event.workspace_id in (None, s.workspace_id)]
        for sub in targets:
            try:
                sub.loop.call_soon_threadsafe(self._offer, sub.queue, event)
            except RuntimeError:  # loop already closed
                self._remove(sub)
        for listener in self._listeners.get(event.type, []):
            try:
                listener(event)
            except Exception:
                log.exception("Listener for %s failed", event.type)

    @staticmethod
    def _offer(queue: asyncio.Queue[Event], event: Event) -> None:
        if queue.full():  # a stalled client loses its oldest event, never blocks the engine
            queue.get_nowait()
        queue.put_nowait(event)

    def _remove(self, sub: _Subscriber) -> None:
        with self._lock:
            self._subscribers.discard(sub)

    async def stream(
        self,
        workspace_id: int,
        is_disconnected: Callable[[], Awaitable[bool]],
        heartbeat: float = HEARTBEAT_SECONDS,
    ) -> AsyncIterator[str]:
        sub = _Subscriber(workspace_id, asyncio.get_running_loop(), asyncio.Queue(maxsize=256))
        with self._lock:
            self._subscribers.add(sub)
        try:
            yield "retry: 3000\nevent: ready\ndata: {}\n\n"
            while not await is_disconnected():
                try:
                    event = await asyncio.wait_for(sub.queue.get(), timeout=heartbeat)
                    yield event.encode()
                except TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self._remove(sub)


def emit(session: Session, workspace_id: int | None, event_type: str, data: dict[str, Any]) -> None:
    """Queue an event that is published only if this transaction commits."""
    session.info.setdefault("events", []).append(Event(event_type, workspace_id, data))


def attach_bus(session_factory: Any, bus: EventBus) -> None:
    @sa_event.listens_for(session_factory, "after_commit")
    def _publish(session: Session) -> None:
        for item in session.info.pop("events", []):
            bus.publish(item)

    @sa_event.listens_for(session_factory, "after_rollback")
    def _discard(session: Session) -> None:
        session.info.pop("events", None)
