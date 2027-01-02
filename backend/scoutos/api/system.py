from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import select

from ..core.clock import iso, utcnow
from ..core.deps import Admin, Ctx, Viewer
from ..db import search_index
from ..db.models import AuditLog
from ..ops.backup import backup_path, backups, create_backup
from ..ops.digest import build
from ..ops.health import diagnostics, health, search_state
from ..ops.updates import UpdateError, Updates

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health_check(ctx: Ctx, response: Response) -> dict[str, Any]:
    result = health(ctx)
    if result["status"] == "down":
        response.status_code = 503
    return result


@router.get("/system/diagnostics")
def system_diagnostics(c: Admin) -> dict[str, Any]:
    return diagnostics(c.ctx, c.db, c.workspace)


@router.post("/system/checkpoint")
def checkpoint(c: Admin) -> dict[str, Any]:
    """Give the disk space of the write-ahead log back. Ordinary checkpoints empty the log but leave the file as large
    as it once was. Busy if somebody was still reading after a few seconds: nothing is lost, and it can be tried again."""
    before = c.ctx.db.sizes()["wal"]
    c.audit("storage.checkpoint", wal_bytes=before)
    c.db.commit()  # also ends our own read, which would be in the way
    done = c.ctx.db.checkpoint(patience=5)
    return {"wal_before_bytes": before, "wal_after_bytes": c.ctx.db.sizes()["wal"], "busy": int(not done)}


@router.post("/system/rebuild-fts")
def rebuild_search(c: Admin) -> dict[str, Any]:
    c.audit("storage.rebuild_search")
    c.db.commit()
    with c.ctx.db.engine.connect() as conn:
        made = search_index.remake(conn)
    state = search_state(c.ctx, fresh=True)
    return {"ok": bool(state["ok"]), "tables_rebuilt": made}


@router.get("/backups")
def list_backups(c: Admin) -> dict[str, Any]:
    return {"items": backups(c.ctx), "retention_days": c.ctx.settings.backup_retention_days}


@router.post("/backups", status_code=201)
def back_up_now(c: Admin) -> dict[str, Any]:
    c.audit("backup.create")
    c.db.commit()
    return create_backup(c.ctx)


@router.get("/backups/{name}")
def download_backup(name: str, c: Admin) -> FileResponse:
    path = backup_path(c.ctx, name)
    if not path:
        raise HTTPException(404, "Not found")
    c.audit("backup.download", "backup", name)
    c.db.commit()
    return FileResponse(path, media_type="application/vnd.sqlite3", filename=name)


def _updates(c: Any) -> Updates:
    return c.ctx.services["updates"]


@router.get("/updates")
def update_status(c: Viewer) -> dict[str, Any]:
    return _updates(c).status()


@router.post("/updates/check")
def check_for_updates(c: Admin) -> dict[str, Any]:
    _updates(c).check()
    return _updates(c).status()


@router.post("/updates/install", status_code=202)
def install_update(c: Admin) -> dict[str, Any]:
    """Desktop app only. Makes a backup, then the app replaces its program files and starts again."""
    c.audit("update.install")
    c.db.commit()
    try:
        _updates(c).install()
    except UpdateError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _updates(c).status()


@router.get("/audit")
def audit_log(c: Admin, before: int | None = None, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    where = [(AuditLog.workspace_id == c.ws) | AuditLog.workspace_id.is_(None)]
    if before:
        where.append(AuditLog.id < before)
    rows = c.db.scalars(select(AuditLog).where(*where).order_by(AuditLog.id.desc()).limit(limit)).all()
    fields = ("id", "actor", "action", "entity_type", "entity_id", "detail", "ip")
    items = [{f: getattr(r, f) for f in fields} | {"created_at": iso(r.created_at)} for r in rows]
    return {"items": items, "next": rows[-1].id if len(rows) == limit else None}


@router.get("/digest", response_model=None)
def digest(c: Viewer, days: Literal["7", "30"] = "7", format: Literal["json", "markdown"] = "json") -> Any:
    """What happened lately, as Markdown. Put together from the database alone: no AI and no request to anyone."""
    text = build(c.db, c.workspace, days=int(days))
    if format == "json":
        return {"markdown": text}
    name = f"scoutos-digest-{utcnow():%Y-%m-%d}.md"
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    return Response(text, media_type="text/markdown; charset=utf-8", headers=headers)
