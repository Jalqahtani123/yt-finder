from __future__ import annotations

import shutil
import time
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import __version__
from ..context import AppContext
from ..core.clock import iso, utcnow
from ..db import search_index
from ..db.models import SystemState, Workspace
from .backup import backups

INDEX_CHECK = 600  # seconds. Comparing the index with every row takes a moment, and holds up writers meanwhile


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
    scheduler = ctx.services.get("scheduler")
    if scheduler:
        checks["scheduler"] = "ok" if scheduler.alive else "stopped"
    free = shutil.disk_usage(ctx.settings.data_dir).free
    checks["disk"] = "ok" if free > 200 * 1024 * 1024 else "less than 200 MB free"
    healthy = checks["database"] == "ok"
    status = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    return {"status": status if healthy else "down", "version": __version__, "checks": checks}


def key_works(ctx: AppContext) -> bool:
    """Whether the key is where the next start will look for it. Only yes or no: the key itself goes nowhere."""
    try:
        key = ctx.settings.encryption_key or (ctx.settings.data_dir / ".encryption_key").read_text("utf-8").strip()
        Fernet(key.encode())
    except (OSError, ValueError):
        return False
    return True


def search_state(ctx: AppContext, fresh: bool = False) -> dict[str, Any]:
    """Which search is used, and what the last comparison of the index with the rows said."""
    known = ctx.services.get("search_state")
    if known and not fresh and time.monotonic() - known[0] < INDEX_CHECK:
        return known[1]
    with ctx.db.engine.connect() as conn:
        ready = search_index.ready(conn)
        fine = not ready or search_index.healthy(conn)
        conn.rollback()
    state = {"engine": "fts5" if ready else "like", "ok": fine, "checked_at": iso(utcnow())}
    ctx.services["search_state"] = (time.monotonic(), state)
    return state


def _scheduler(ctx: AppContext) -> dict[str, Any]:
    worker = ctx.services.get("scheduler")
    if not worker:
        return {"state": "paused", "age_seconds": None, "job": ""}
    return {"state": worker.state, "age_seconds": round(worker.age), "job": worker.job}


def _plugins(ctx: AppContext, s: Session, workspace: Workspace) -> dict[str, int]:
    service = ctx.services.get("plugins")
    items = service.view(s, workspace) if service else []
    return {
        "installed": len(items),
        "enabled": sum(bool(p["enabled"]) for p in items),
        "errors": sum(p["health"] in ("error", "broken") for p in items),
    }


def diagnostics(ctx: AppContext, s: Session, workspace: Workspace) -> dict[str, Any]:
    """For administrators: the public checks plus sizes, switches and when each job last ran."""
    st = ctx.settings
    jobs = {}
    for row in s.scalars(select(SystemState).where(SystemState.key.startswith("job:"))):
        name, _, owner = row.key.removeprefix("job:").partition(":")
        if not owner or owner == str(workspace.id):
            jobs[name] = row.value["ran_at"]
    plugins = _plugins(ctx, s, workspace)
    s.rollback()  # the sizes and the index check should not wait for this read
    sizes, kept = ctx.db.sizes(), backups(ctx)
    return health(ctx) | {
        "mode": ctx.services["updates"].method if "updates" in ctx.services else "source",
        "database_bytes": sizes["database"] + sizes["wal"] + sizes["shm"],
        "storage": sizes,
        "disk_free_bytes": shutil.disk_usage(st.data_dir).free,
        "backup": {"latest": kept[0]["created_at"] if kept else None, "count": len(kept), "bytes": sum(b["size"] for b in kept)},
        "encryption_key": key_works(ctx),
        "plugins": plugins,
        "scheduler": _scheduler(ctx),
        "search": search_state(ctx),
        "jobs": jobs,
        "started_at": iso(ctx.started_at),
        "quota": ctx.quota(workspace.id).snapshot(),
        "switches": {
            "dry_run": st.dry_run,
            "outreach_enabled": ctx.flag(workspace, "outreach_enabled"),
            "vision_scoring_enabled": ctx.flag(workspace, "vision_scoring_enabled"),
            "discord_bot_enabled": st.discord_bot_enabled,
            "browser_enabled": st.browser_enabled,
            "scheduler_enabled": st.scheduler_enabled,
        },
    }  # fmt: skip
