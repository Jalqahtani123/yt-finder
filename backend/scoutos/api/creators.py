from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..core.deps import Reviewer, Viewer
from ..db.models import IS_CREATOR, Creator
from ..entities import directory
from ..leads.filters import Leads, Status, by_status, conditions, decorate
from ..leads.timeline import timeline
from ..learning.feedback import Action, FeedbackError, Reason, grade, undo
from .serializers import add_linked, creator_brief, creator_out

router = APIRouter(prefix="/api/creators", tags=["review queue"])
SORTS = {
    "score": Creator.ai_score,
    "promo": Creator.promo_score,
    "newest": Creator.found_at,
    "subscribers": Creator.subscribers,
}


Integrity = Literal["verified", "needs_review", "suspected"]


class FeedbackIn(BaseModel):
    action: Action
    reason: Reason | None = None
    note: str = Field("", max_length=500)


@router.get("")
def list_creators(
    c: Viewer,
    q: Leads,
    status: Status = "pending",
    sort: Literal["score", "promo", "newest", "subscribers"] = "score",
    reverse: bool = False,
    search: str = Query("", max_length=100),
    platform: list[str] = Query([], max_length=20),
    integrity: list[Integrity] = Query([]),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    where = [Creator.workspace_id == c.ws, IS_CREATOR, *conditions(Creator, c.ws, status, q)]
    if platform:
        where.append(Creator.platform.in_(platform))
    if integrity:
        where.append(Creator.integrity_badge.in_(integrity))
    if search.strip():
        term = f"%{search.strip()}%"
        where.append(or_(Creator.title.ilike(term), Creator.handle.ilike(term), Creator.email.ilike(term)))
    rows = c.db.scalars(
        select(Creator)
        .where(*where)
        .order_by(SORTS[sort].asc() if reverse else SORTS[sort].desc(), Creator.id.desc())
        .options(selectinload(Creator.videos), selectinload(Creator.query))
        .limit(limit)
        .offset(offset)
    ).all()
    counts = directory.counts(c.db, c.ws).get("creator", {})
    total = c.db.scalar(select(func.count(Creator.id)).where(*where))
    return {"items": _full(c, rows), "total": total, "counts": counts}


def _full(c: Viewer, rows: list[Creator], full: bool = False) -> list[dict[str, Any]]:
    items = add_linked(c.db, [creator_out(r, full) for r in rows], rows)
    return decorate(c.db, c.ws, Creator, items)


@router.get("/search")
def search_creators(c: Viewer, q: str = Query(min_length=2, max_length=100)) -> list[dict[str, Any]]:
    term = f"%{q}%"
    rows = c.db.scalars(
        select(Creator)
        .where(
            Creator.workspace_id == c.ws,
            IS_CREATOR,
            Creator.status != "filtered",
            or_(Creator.title.ilike(term), Creator.handle.ilike(term)),
        )
        .order_by(Creator.ai_score.desc())
        .limit(8)
    )
    return [creator_brief(r) for r in rows]


@router.get("/facets")
def facets(c: Viewer, status: Status = "pending") -> dict[str, list[dict[str, Any]]]:
    """The values worth filtering by, with how many there are of each."""
    result = {}
    for name, column in (("platform", Creator.platform), ("integrity", Creator.integrity_badge)):
        mine = (Creator.workspace_id == c.ws, IS_CREATOR, *by_status(Creator, status))
        count = func.count()
        rows = c.db.execute(select(column, count).where(*mine).group_by(column).order_by(count.desc()))
        found = [{"value": value, "count": n} for value, n in rows if value]
        if len(found) > 1:
            result[name] = found
    return result


@router.get("/{creator_id}")
def get_creator(creator_id: int, c: Viewer) -> dict[str, Any]:
    return _full(c, [c.get(Creator, creator_id)], full=True)[0]


@router.get("/{creator_id}/timeline")
def creator_timeline(
    creator_id: int,
    c: Viewer,
    kind: Literal["", "decisions", "browser", "outreach", "notes", "checks"] = "",
    cursor: str = Query("", max_length=40),
    oldest: bool = False,
    limit: int = Query(100, ge=1, le=200),
) -> dict[str, Any]:
    """What happened to this creator, newest first unless asked otherwise."""
    return timeline(c.db, c.get(Creator, creator_id), kind, cursor, limit, oldest)


@router.post("/{creator_id}/feedback")
def give_feedback(creator_id: int, body: FeedbackIn, c: Reviewer) -> dict[str, Any]:
    creator = c.get(Creator, creator_id)
    try:
        event = grade(c.db, c.workspace, creator, body.action, body.reason, body.note, c.user)
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit(f"creator.{body.action}", "creator", creator.id, reason=body.reason, note=body.note)
    c.db.commit()
    return _full(c, [creator])[0] | {"event_id": event.id}


@router.post("/{creator_id}/undo")
def undo_feedback(creator_id: int, c: Reviewer) -> dict[str, Any]:
    creator = c.get(Creator, creator_id)
    try:
        undo(c.db, c.workspace, creator)
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit("creator.undo", "creator", creator.id)
    c.db.commit()
    return _full(c, [creator])[0]
