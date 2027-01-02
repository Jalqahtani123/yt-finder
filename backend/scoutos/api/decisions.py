"""Exact undo, and one action for many leads."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import AliasChoices, BaseModel, Field

from ..core.deps import Current, Reviewer
from ..core.undo import Recent
from ..leads import decide
from ..learning.feedback import FeedbackError

router = APIRouter(prefix="/api", tags=["decisions"])


class BulkIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=decide.MOST)
    action: Literal["approve", "strong_approve", "reject", "ban", "skip", "tag", "untag"]
    reason: str | None = Field(None, max_length=40, validation_alias=AliasChoices("reason_code", "reason"))
    note: str = Field("", max_length=500)
    tag: str = Field("", max_length=48)


def _recent(c: Current) -> Recent:
    return c.ctx.services.setdefault("bulk", Recent())


def _bulk(c: Current, kind: decide.Kind, body: BulkIn) -> dict[str, Any]:
    try:
        reason = decide.reason_for(kind, body.reason)
    except ValueError as exc:
        raise HTTPException(422, "Choose one of the listed reasons") from exc
    try:
        done = decide.at_once(
            c.db, c.workspace, c.user, kind, body.ids, body.action, reason, body.note.strip(), body.tag
        )
    except FeedbackError as exc:
        raise HTTPException(404, str(exc)) from exc
    token = ""
    if done.done:
        token = decide.new_token()
        _recent(c).put((c.ws, token), done)
    c.audit("lead.bulk", kind, None, did=body.action, ids=done.succeeded, skipped=len(done.skipped),
            reason=body.reason, tag=body.tag or None)  # fmt: skip
    c.db.commit()
    return {"succeeded": done.succeeded, "skipped": done.skipped, "undo_token": token}


@router.post("/creators/bulk-action")
def bulk_creators(body: BulkIn, c: Reviewer) -> dict[str, Any]:
    return _bulk(c, "creator", body)


@router.post("/entities/bulk-action")
def bulk_entities(body: BulkIn, c: Reviewer) -> dict[str, Any]:
    return _bulk(c, "entity", body)


class TokenIn(BaseModel):
    token: str = Field(min_length=1, max_length=40)


@router.post("/bulk-undo")
def bulk_undo(body: TokenIn, c: Reviewer) -> dict[str, Any]:
    """Take a change to many leads back. Possible for ten minutes, until the server restarts."""
    before = _recent(c).take((c.ws, body.token))
    if not before:
        raise HTTPException(404, "This can no longer be undone here")
    done = decide.undo_all(c.db, c.workspace, before)
    c.audit("lead.bulk", before.kind, None, did=f"undo {before.action}", ids=done.succeeded, skipped=len(done.skipped),
            tag=before.tag or None)  # fmt: skip
    c.db.commit()
    return {"succeeded": done.succeeded, "skipped": done.skipped}


@router.post("/feedback/{event_id}/undo")
def undo_event(event_id: int, c: Reviewer, kind: decide.Kind = "creator") -> dict[str, Any]:
    """Take exactly this decision back. Refused if there has been another one since."""
    try:
        lead = decide.take_back(c.db, c.workspace, kind, event_id)
    except LookupError as exc:
        raise HTTPException(404, "Not found") from exc
    except FeedbackError as exc:
        raise HTTPException(409, str(exc)) from exc
    c.audit(f"{kind}.undo", "creator" if kind == "creator" else lead.entity_type, lead.id, event=event_id)  # type: ignore[union-attr]
    c.db.commit()
    return {f"{kind}_id": lead.id, "status": lead.status}
