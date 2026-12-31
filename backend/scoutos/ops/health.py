from __future__ import annotations

import shutil
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .. import __version__
from ..context import AppContext
from ..core.clock import iso
from ..db.models import SystemState, Workspace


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


def diagnostics(ctx: AppContext, s: Session, workspace: Workspace) -> dict[str, Any]:
    """For administrators: the public checks plus sizes, switches and when each job last ran."""
    st = ctx.settings
    jobs = {}
    for row in s.scalars(select(SystemState).where(SystemState.key.startswith("job:"))):
        name, _, owner = row.key.removeprefix("job:").partition(":")
        if not owner or owner == str(workspace.id):
            jobs[name] = row.value["ran_at"]
    size = sum(p.stat().st_size for p in st.data_dir.glob("scoutos.db*"))
    usage = shutil.disk_usage(st.data_dir)
    return health(ctx) | {
        "database_bytes": size,
        "disk_free_bytes": usage.free,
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
    }
