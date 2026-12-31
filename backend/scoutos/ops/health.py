from __future__ import annotations

import shutil
from typing import Any

from sqlalchemy import text

from .. import __version__
from ..context import AppContext


def health(ctx: AppContext) -> dict[str, Any]:
    """Safe to expose without signing in: no paths, names or configuration values."""
    checks: dict[str, str] = {}
    try:
        with ctx.db.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
            mode = conn.execute(text("PRAGMA journal_mode")).scalar()
        checks["database"] = "ok" if mode == "wal" else f"journal mode is {mode}"
    except Exception:
        checks["database"] = "unavailable"
    engine_thread = ctx.engine._thread if ctx.engine else None
    checks["engine"] = "ok" if engine_thread and engine_thread.is_alive() else "stopped"
    free = shutil.disk_usage(ctx.settings.data_dir).free
    checks["disk"] = "ok" if free > 200 * 1024 * 1024 else "less than 200 MB free"
    healthy = checks["database"] == "ok"
    status = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": status if healthy else "down", "version": __version__, "checks": checks}
