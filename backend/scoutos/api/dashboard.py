from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select

from ..core.activity import activity_out
from ..core.deps import Reviewer, Viewer
from ..db.models import ActivityLog, BrowserSession, Creator, Entity, OutreachMessage
from ..discovery.engine import EngineError
from ..entities import directory
from ..entities import metrics as entity_metrics
from ..entities.schemas import EntityType
from ..leads.pipeline import pipeline
from ..learning import metrics

router = APIRouter(prefix="/api", tags=["command center"])


def _numbers(c: Viewer, entity_type: str) -> dict[str, Any]:
    if entity_type == "creator":
        return {
            "kpis": metrics.kpis(c.db, c.ws),
            "trends": metrics.trends(c.db, c.ws),
            "regions": metrics.breakdown(c.db, c.ws, Creator.country),
            "languages": metrics.breakdown(c.db, c.ws, Creator.spoken_language),
            "reasons": metrics.rejection_reasons(c.db, c.ws),
            "cities": [],
            "sources": [],
        }
    args = (c.db, c.ws, entity_type)
    return {
        "kpis": entity_metrics.kpis(*args),
        "trends": entity_metrics.trends(*args),
        "regions": entity_metrics.breakdown(*args, Entity.country),
        "languages": [],
        "reasons": entity_metrics.reasons(*args),
        "cities": entity_metrics.breakdown(*args, Entity.city),
        "sources": entity_metrics.breakdown(*args, Entity.source_plugin),
    }


@router.get("/dashboard")
def dashboard(c: Viewer, entity_type: EntityType = "creator") -> dict[str, Any]:
    activity = c.db.scalars(
        select(ActivityLog).where(ActivityLog.workspace_id == c.ws).order_by(ActivityLog.id.desc()).limit(60)
    )
    result = {
        "entity_type": entity_type,
        **_numbers(c, entity_type),
        "pipeline": pipeline(c.db, c.ws, entity_type),
        "activity": [activity_out(a) for a in activity],
        "engine": c.ctx.engine.status(c.workspace),
        "ai": {"provider": c.ctx.store.active_ai(c.workspace), "demo": c.workspace.is_demo},
        "dry_run": c.ctx.settings.dry_run,
    }
    c.db.rollback()
    result["quota"] = c.ctx.quota(c.ws).snapshot()
    result["youtube_problem"] = c.ctx.engine.problems.get(c.ws)
    return result


@router.get("/quota")
def quota(c: Viewer) -> dict[str, Any]:
    """Today's use of the YouTube API, and when it starts again."""
    c.db.rollback()
    return c.ctx.quota(c.ws).snapshot()


@router.get("/badges")
def badges(c: Viewer) -> dict[str, Any]:
    """The few numbers the menu shows. Cheap enough to ask for after every change."""
    pending = sum(by_status.get("pending", 0) for by_status in directory.counts(c.db, c.ws).values())
    drafts = select(func.count(OutreachMessage.id)).filter_by(workspace_id=c.ws, direction="out", status="draft")
    working = ("starting", "running", "paused", "human", "needs_human")
    live = set(
        c.db.scalars(
            select(BrowserSession.status).filter_by(workspace_id=c.ws).filter(BrowserSession.status.in_(working))
        )
    )
    browser = "needs_human" if "needs_human" in live else "running" if live else None
    return {"pending": pending, "drafts": c.db.scalar(drafts) or 0, "browser": browser}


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
