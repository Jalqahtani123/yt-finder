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

    def checkpoint(self, wait: bool = True, patience: int = 30) -> bool:
        """Move the write-ahead log into the database file. Without `wait` it never holds up a reader or writer, and the
        log keeps its size on the disk. Returns whether all of it was moved within `patience` seconds."""
        with self.engine.connect() as conn:
            conn.execute(text(f"PRAGMA busy_timeout={patience * 1000}"))
            busy, _, _ = conn.execute(text(f"PRAGMA wal_checkpoint({'TRUNCATE' if wait else 'PASSIVE'})")).one()
            conn.execute(text("PRAGMA busy_timeout=30000"))
        log.info("WAL checkpoint %s", "incomplete (readers active)" if busy else "complete")
        return not busy

    def sizes(self) -> dict[str, int]:
        """Bytes on the disk, and how many of them in the database file are free for new rows."""
        found = {name: self.path.with_name(self.path.name + end) for name, end in
                 (("database", ""), ("wal", "-wal"), ("shm", "-shm"))}  # fmt: skip
        with self.engine.connect() as conn:
            free, page = (
                conn.execute(text(f"PRAGMA {name}")).scalar() or 0 for name in ("freelist_count", "page_size")
            )
        return {name: path.stat().st_size if path.exists() else 0 for name, path in found.items()} | {
            "free": free * page
        }

    def close(self) -> None:
        try:
            self.checkpoint()
        finally:
            self.engine.dispose()
