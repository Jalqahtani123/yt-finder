"""Keeps what was just deleted for a few minutes, so that Undo can bring it back. Gone after a restart."""

from __future__ import annotations

import threading
import time
from typing import Any


def fields(row: Any) -> dict[str, Any]:
    """Every column of a database row, to make the same row again."""
    return {column.name: getattr(row, column.name) for column in row.__table__.columns}


class Recent:
    def __init__(self, seconds: float = 600, most: int = 200) -> None:
        self.seconds, self.most = seconds, most
        self._items: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def put(self, key: Any, value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            self._items = {k: v for k, v in self._items.items() if v[0] > now - self.seconds}
            self._items[key] = (now, value)
            while len(self._items) > self.most:
                self._items.pop(next(iter(self._items)))

    def look(self, key: Any) -> Any | None:
        """Leaves it there, for what may be asked for twice."""
        with self._lock:
            found = self._items.get(key)
        return found[1] if found and found[0] > time.monotonic() - self.seconds else None

    def take(self, key: Any) -> Any | None:
        with self._lock:
            found = self._items.pop(key, None)
        return found[1] if found and found[0] > time.monotonic() - self.seconds else None
