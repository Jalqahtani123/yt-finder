"""Possible duplicates: list them, compare two, and say what they are."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ..core.activity import record
from ..core.deps import Current, Reviewer, Viewer
from ..core.events import emit
from ..db.models import CONTACT_PLATFORM, Creator, Entity
from ..entities import review
from ..leads import duplicates
from ..leads.decide import model
from ..leads.merge import MergeError, merge, suggest
from ..learning import feedback
from ..learning.feedback import Action, FeedbackError

router = APIRouter(prefix="/api/duplicates", tags=["duplicates"])


def _load(c: Current, kind: duplicates.Kind, lead_id: int) -> Creator | Entity:
    lead = c.get(model(kind), lead_id)
    if isinstance(lead, Creator) and lead.platform == CONTACT_PLATFORM:
        raise HTTPException(404, "Not found")
    return lead


@router.get("")
def pairs(
    c: Viewer,
    creator_id: int | None = None,
    entity_id: int | None = None,
    run_id: int | None = None,
    status: Literal["open"] = "open",
    kind: duplicates.Kind | None = None,
    limit: int = Query(20, ge=1, le=100),
) -> dict[str, Any]:
    """For one lead, all it may be a duplicate of. Otherwise the pairs in which somebody still has to decide."""
    lead = creator_id if creator_id is not None else entity_id
    if lead is not None:
        kinds: list[duplicates.Kind] = ["creator" if creator_id is not None else "entity"]
        _load(c, kinds[0], lead)
    else:
        kinds = ["entity"] if run_id is not None else [kind] if kind else ["creator", "entity"]
    found, total = [], 0
    for one in kinds:
        mine = duplicates.find(c.db, c.ws, one, lead, run_id, waiting=lead is None and run_id is None)
        total += len(mine)
        mine = mine[:limit]
        sides = duplicates.briefs(c.db, one, list({i for pair in mine for i in (pair.first, pair.second)}))
        for pair in mine:
            a, b = (c.db.get(model(one), i) for i in (pair.first, pair.second))
            found.append({"kind": one, "level": pair.level, "reasons": pair.reasons, "first": sides[pair.first],
                          "second": sides[pair.second], "picks": suggest(c.db, a, b)})  # fmt: skip
    return {"pairs": found[:limit], "total": total}


class ResolveIn(BaseModel):
    action: Literal["merge", "keep_both", "skip_new", "reopen"]
    kind: duplicates.Kind
    first_id: int
    second_id: int
    picks: dict[str, int] = Field(default_factory=dict, max_length=20)


@router.post("/resolve")
def resolve(body: ResolveIn, c: Reviewer) -> dict[str, Any]:
    """`merge` makes one of the two and cannot be undone. `keep_both` never asks about this pair again, until it is
    reopened. `skip_new` skips the one that was found later, which `/api/feedback/{event_id}/undo` takes back."""
    ids = (body.first_id, body.second_id)
    a, b = (_load(c, body.kind, i) for i in ids)
    if a.id == b.id:
        raise HTTPException(422, "These are the same lead")
    target = "creator" if body.kind == "creator" else a.entity_type  # type: ignore[union-attr]
    if body.action == "merge":
        return _merge(c, body, target)
    if body.action == "skip_new":
        return _skip(c, body.kind, max(a, b, key=lambda lead: lead.id), target)
    (duplicates.dismiss if body.action == "keep_both" else duplicates.reopen)(c.db, c.ws, body.kind, *ids)
    c.audit("duplicate." + body.action, target, min(ids), other=max(ids))
    for lead in (a, b):
        emit(c.db, c.ws, "creator.updated" if body.kind == "creator" else "entity.updated", {"ref": f"{body.kind}:{lead.id}"})  # fmt: skip
    c.db.commit()
    return {"ok": True}


def _merge(c: Current, body: ResolveIn, target: str) -> dict[str, Any]:
    try:
        done = merge(c.db, c.workspace, body.kind, body.first_id, body.second_id, body.picks)
    except LookupError as exc:
        raise HTTPException(404, "Not found") from exc
    except MergeError as exc:
        raise HTTPException(422, str(exc)) from exc
    lead = done["lead"]
    c.audit("duplicate_merged", target, lead.id, absorbed=done["gone"], title=done["title"], moved=done["moved"],
            picks=done["picks"], before=done["before"])  # fmt: skip
    record(c.db, c.ws, "approved", f"Merged {done['title']} into {lead.title}", "info")
    c.db.commit()
    return {"ok": True, "id": lead.id, "ref": f"{body.kind}:{lead.id}", "moved": done["moved"]}


def _skip(c: Current, kind: duplicates.Kind, lead: Creator | Entity, target: str) -> dict[str, Any]:
    if lead.status != "pending":
        raise HTTPException(409, "That one has been decided already")
    try:
        event = (feedback if kind == "creator" else review).grade(c.db, c.workspace, lead, Action.SKIP, user=c.user)  # type: ignore[arg-type]
    except FeedbackError as exc:
        raise HTTPException(409, str(exc)) from exc
    c.audit("duplicate.skip_new", target, lead.id)
    c.db.commit()
    return {"ok": True, "id": lead.id, "title": lead.title, "event_id": event.id}
