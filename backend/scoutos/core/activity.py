"""Activity ticker and audit trail."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from ..db.models import ActivityLog, AuditLog, User
from .clock import iso
from .events import emit


def activity_out(row: ActivityLog) -> dict[str, Any]:
    return {
        "id": row.id,
        "kind": row.kind,
        "level": row.level,
        "message": row.message,
        "data": row.data,
        "created_at": iso(row.created_at),
    }


def record(s: Session, workspace_id: int, kind: str, message: str, level: str = "info", **data: Any) -> ActivityLog:
    row = ActivityLog(workspace_id=workspace_id, kind=kind, level=level, message=message, data=data)
    s.add(row)
    s.flush()
    emit(s, workspace_id, "activity", activity_out(row))
    return row


def audit(
    s: Session,
    user: User | None,
    action: str,
    entity_type: str = "",
    entity_id: Any = None,
    workspace_id: int | None = None,
    ip: str | None = None,
    **detail: Any,
) -> None:
    s.add(
        AuditLog(
            workspace_id=workspace_id if workspace_id is not None else (user.workspace_id if user else None),
            user_id=user.id if user else None,
            actor=user.username if user else "system",
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            detail=detail,
            ip=ip,
        )
    )
