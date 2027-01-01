"""Engine and session management for SQLite in WAL mode."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

log = logging.getLogger(__name__)


class Database:
    """Rule for callers: never hold an open write transaction across a network call."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            f"sqlite:///{path}",
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_size=20,
            max_overflow=20,
        )
        event.listen(self.engine, "connect", self._pragmas)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    @staticmethod
    def _pragmas(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self.sessions()
        try:
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise
        finally:
            s.close()

    def checkpoint(self, wait: bool = True) -> None:
        """Move the write-ahead log into the database file. Without `wait` it never holds up a reader or writer."""
        with self.engine.connect() as conn:
            busy, _, _ = conn.execute(text(f"PRAGMA wal_checkpoint({'TRUNCATE' if wait else 'PASSIVE'})")).one()
        log.info("WAL checkpoint %s", "incomplete (readers active)" if busy else "complete")

    def close(self) -> None:
        try:
            self.checkpoint()
        finally:
            self.engine.dispose()
