"""Consistent copies of the database, made while the app runs."""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import text

from ..context import AppContext
from ..core.clock import iso, parse_rfc3339, utcnow

log = logging.getLogger(__name__)
NAME = re.compile(r"scoutos-(\d{8})-(\d{6})\.db")


def _taken(path: Path) -> datetime | None:
    m = NAME.fullmatch(path.name)
    return parse_rfc3339(f"{m[1][:4]}-{m[1][4:6]}-{m[1][6:]}T{m[2][:2]}:{m[2][2:4]}:{m[2][4:]}Z") if m else None


def backups(ctx: AppContext) -> list[dict[str, Any]]:
    folder = ctx.settings.backup_dir
    files = [(p, at) for p in folder.glob("scoutos-*.db") if (at := _taken(p))] if folder.is_dir() else []
    return [
        {"name": p.name, "size": p.stat().st_size, "created_at": iso(at)}
        for p, at in sorted(files, key=lambda x: x[1], reverse=True)
    ]


def backup_path(ctx: AppContext, name: str) -> Path | None:
    path = ctx.settings.backup_dir / name
    return path if NAME.fullmatch(name) and path.is_file() else None


def snapshot(ctx: AppContext, path: Path) -> None:
    """A complete, checked copy of the live database in one file. Others can read and write meanwhile."""
    with ctx.db.engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        conn.execute(text("VACUUM INTO :path"), {"path": str(path)})
    check = sqlite3.connect(path)
    try:
        if check.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("The new backup failed its integrity check")
    finally:
        check.close()


def create_backup(ctx: AppContext, now: datetime | None = None) -> dict[str, Any]:
    """It takes its final name only once it is complete and checked."""
    now, folder = now or utcnow(), ctx.settings.backup_dir
    folder.mkdir(parents=True, exist_ok=True)
    with suppress(OSError):  # some network shares do not support this
        folder.chmod(0o700)
    final = folder / f"scoutos-{now:%Y%m%d-%H%M%S}.db"
    partial = final.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    try:
        snapshot(ctx, partial)
        partial.chmod(0o600)
        partial.replace(final)
    finally:
        partial.unlink(missing_ok=True)
    cutoff = now - timedelta(days=ctx.settings.backup_retention_days)
    for old in folder.glob("scoutos-*.db"):
        taken = _taken(old)
        if taken and taken < cutoff:
            old.unlink(missing_ok=True)
    log.info("Backup written: %s", final.name)
    return {"name": final.name, "size": final.stat().st_size, "created_at": iso(now)}
