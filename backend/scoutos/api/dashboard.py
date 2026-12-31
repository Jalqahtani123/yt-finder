from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from ..core.activity import activity_out
from ..core.deps import Reviewer, Viewer
from ..db.models import ActivityLog, Creator
from ..discovery.engine import EngineError
from ..learning import metrics

router = APIRouter(prefix="/api", tags=["command center"])


@router.get("/dashboard")
def dashboard(c: Viewer) -> dict[str, Any]:
    activity = c.db.scalars(
        select(ActivityLog).where(ActivityLog.workspace_id == c.ws).order_by(ActivityLog.id.desc()).limit(60)
    )
    result = {
        "kpis": metrics.kpis(c.db, c.ws),
        "trends": metrics.trends(c.db, c.ws),
        "regions": metrics.breakdown(c.db, c.ws, Creator.country),
        "languages": metrics.breakdown(c.db, c.ws, Creator.spoken_language),
        "reasons": metrics.rejection_reasons(c.db, c.ws),
        "activity": [activity_out(a) for a in activity],
        "engine": c.ctx.engine.status(c.workspace),
        "ai": {"provider": c.ctx.store.active_ai(c.workspace), "demo": c.workspace.is_demo},
        "dry_run": c.ctx.settings.dry_run,
    }
    c.db.rollback()
    result["quota"] = c.ctx.quota(c.ws).snapshot()
    return result


@router.post("/engine/{action}")
def control_engine(action: str, c: Reviewer) -> dict[str, Any]:
    engine = c.ctx.engine
    actions = {"start": engine.start, "pause": engine.pause, "run-once": engine.run_once}
    if action not in actions:
        raise HTTPException(404, "Unknown action")
    c.audit(f"engine.{action}")
    c.db.commit()
    try:
        actions[action](c.workspace)
    except EngineError as exc:
        raise HTTPException(409, str(exc)) from exc
    c.db.refresh(c.workspace)
    return engine.status(c.workspace)


@router.get("/events")
async def events(request: Request, c: Viewer) -> StreamingResponse:
    """Server-sent events for the current workspace, with a heartbeat every 15 seconds."""
    workspace_id, bus = c.ws, c.ctx.bus
    c.db.close()  # do not hold a pooled connection for the life of the stream
    return StreamingResponse(
        bus.stream(workspace_id, request.is_disconnected),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
