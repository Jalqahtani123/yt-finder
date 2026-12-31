from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from ..core.deps import Reviewer, Viewer
from ..db.models import IS_CREATOR, Creator
from ..learning.feedback import Action, FeedbackError, Reason, grade, undo
from .serializers import add_linked, creator_brief, creator_out

router = APIRouter(prefix="/api/creators", tags=["review queue"])
SORTS = {
    "score": Creator.ai_score.desc(),
    "promo": Creator.promo_score.desc(),
    "newest": Creator.found_at.desc(),
    "subscribers": Creator.subscribers.desc(),
}


class FeedbackIn(BaseModel):
    action: Action
    reason: Reason | None = None
    note: str = Field("", max_length=500)


@router.get("")
def list_creators(
    c: Viewer,
    status: Literal["pending", "approved", "rejected", "banned", "skipped", "filtered"] = "pending",
    sort: Literal["score", "promo", "newest", "subscribers"] = "score",
    search: str = Query("", max_length=100),
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    where = [Creator.workspace_id == c.ws, IS_CREATOR, Creator.status == status]
    if search.strip():
        term = f"%{search.strip()}%"
        where.append(or_(Creator.title.ilike(term), Creator.handle.ilike(term), Creator.email.ilike(term)))
    rows = c.db.scalars(
        select(Creator)
        .where(*where)
        .order_by(SORTS[sort], Creator.id.desc())
        .options(selectinload(Creator.videos), selectinload(Creator.query))
        .limit(limit)
        .offset(offset)
    ).all()
    counts = dict(
        c.db.execute(
            select(Creator.status, func.count())
            .where(Creator.workspace_id == c.ws, IS_CREATOR)
            .group_by(Creator.status)
        ).all()
    )
    total = c.db.scalar(select(func.count(Creator.id)).where(*where))
    return {"items": add_linked(c.db, [creator_out(r) for r in rows], rows), "total": total, "counts": counts}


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


@router.get("/{creator_id}")
def get_creator(creator_id: int, c: Viewer) -> dict[str, Any]:
    row = c.get(Creator, creator_id)
    return add_linked(c.db, [creator_out(row, full=True)], [row])[0]


@router.post("/{creator_id}/feedback")
def give_feedback(creator_id: int, body: FeedbackIn, c: Reviewer) -> dict[str, Any]:
    creator = c.get(Creator, creator_id)
    try:
        grade(c.db, c.workspace, creator, body.action, body.reason, body.note, c.user)
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit(f"creator.{body.action}", "creator", creator.id, reason=body.reason, note=body.note)
    c.db.commit()
    return add_linked(c.db, [creator_out(creator)], [creator])[0]


@router.post("/{creator_id}/undo")
def undo_feedback(creator_id: int, c: Reviewer) -> dict[str, Any]:
    creator = c.get(Creator, creator_id)
    try:
        undo(c.db, c.workspace, creator)
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit("creator.undo", "creator", creator.id)
    c.db.commit()
    return add_linked(c.db, [creator_out(creator)], [creator])[0]
