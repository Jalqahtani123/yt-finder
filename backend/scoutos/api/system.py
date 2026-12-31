from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy import select

from ..core.clock import iso
from ..core.deps import Admin, Ctx, Viewer
from ..db.models import AuditLog
from ..ops.backup import backup_path, backups, create_backup
from ..ops.digest import build
from ..ops.health import diagnostics, health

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


@router.get("/audit")
def audit_log(c: Admin, before: int | None = None, limit: int = Query(50, ge=1, le=200)) -> dict[str, Any]:
    where = [(AuditLog.workspace_id == c.ws) | AuditLog.workspace_id.is_(None)]
    if before:
        where.append(AuditLog.id < before)
    rows = c.db.scalars(select(AuditLog).where(*where).order_by(AuditLog.id.desc()).limit(limit)).all()
    fields = ("id", "actor", "action", "entity_type", "entity_id", "detail", "ip")
    items = [{f: getattr(r, f) for f in fields} | {"created_at": iso(r.created_at)} for r in rows]
    return {"items": items, "next": rows[-1].id if len(rows) == limit else None}


@router.get("/digest")
def digest(c: Viewer) -> dict[str, str]:
    return {"markdown": build(c.db, c.workspace)}
