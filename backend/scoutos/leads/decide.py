"""Decisions on leads of either kind: undone exactly, or made for a whole selection at once."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.events import emit
from ..db.models import Creator, Entity, EntityFeedback, FeedbackEvent, Tag, User, Workspace
from ..entities import review
from ..entities import rules as entity_rules
from ..entities.review import EntityReason
from ..learning import feedback, rules
from ..learning.feedback import Action, FeedbackError, Reason
from . import tags

MOST = 200
Kind = Literal["creator", "entity"]
Lead = Creator | Entity
DONE = {"approve": "Approved", "strong_approve": "Approved", "reject": "Rejected", "ban": "Banned", "skip": "Skipped"}


def model(kind: Kind) -> type[Lead]:
    return Creator if kind == "creator" else Entity


def reason_for(kind: Kind, code: str | None) -> Reason | EntityReason | None:
    """The reason as this kind knows it. Raises ValueError if it does not."""
    return (Reason if kind == "creator" else EntityReason)(code) if code else None


def take_back(s: Session, workspace: Workspace, kind: Kind, event_id: int) -> Lead:
    """Undo one decision, if nothing has been decided about the same lead since."""
    event: Any = s.get(FeedbackEvent if kind == "creator" else EntityFeedback, event_id)
    if not event or event.workspace_id != workspace.id:
        raise LookupError
    lead = s.get_one(model(kind), event.creator_id if kind == "creator" else event.entity_id)
    (feedback if kind == "creator" else review).take_back(s, workspace, lead, event)  # type: ignore[arg-type]
    return lead


@dataclass
class Outcome:
    """What a change to a selection did. One that cannot be changed never stops the others."""

    kind: Kind
    action: str
    succeeded: list[int] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    done: list[int] = field(default_factory=list)  # decisions to take back, or leads whose tag really changed
    tag: str = ""


def at_once(
    s: Session,
    workspace: Workspace,
    user: User,
    kind: Kind,
    ids: list[int],
    action: str,
    reason: Reason | EntityReason | None = None,
    note: str = "",
    tag: str = "",
) -> Outcome:
    """Everything in one short transaction that holds the write lock from the start, so it cannot fail half way."""
    s.rollback()
    s.execute(text("BEGIN IMMEDIATE"))
    outcome = Outcome(kind, action, tag=tag)
    label = tags.find_tag(s, workspace.id, tag) if action in ("tag", "untag") else None
    if action in ("tag", "untag") and not label:
        raise FeedbackError("That tag does not exist any more")
    for lead_id in dict.fromkeys(ids):
        lead = s.get(model(kind), lead_id)
        try:
            if not lead or lead.workspace_id != workspace.id:
                raise FeedbackError("Not found any more")
            if label:
                if _label(s, label, kind, lead_id, action == "tag"):
                    outcome.done.append(lead_id)
            elif settled := _settled(lead.status, action):
                raise FeedbackError(settled)
            else:
                grade = feedback.grade if kind == "creator" else review.grade
                event = grade(s, workspace, lead, Action(action), reason, note, user, alone=False)  # type: ignore[arg-type]
                outcome.done.append(event.id)
        except FeedbackError as exc:
            outcome.skipped.append({"id": lead_id, "title": lead.title if lead else "", "reason": str(exc)})
        else:
            outcome.succeeded.append(lead_id)
    _tell(s, workspace, outcome)
    return outcome


def _settled(status: str, action: str) -> str:
    """Why a decision for many leaves this one alone. A ban is only lifted on its own, where someone sees whose it is."""
    if status == "banned":
        return "Already banned"
    done = {"approve": "approved", "skip": "skipped"}.get(action)
    return f"Already {done}" if status == done else ""


def _label(s: Session, label: Tag, kind: Kind, lead_id: int, on: bool) -> bool:
    column = "creator_id" if kind == "creator" else "entity_id"
    return (tags.put if on else tags.drop)(s, label, column, lead_id)


def _tell(s: Session, workspace: Workspace, outcome: Outcome) -> None:
    count, action = len(outcome.succeeded), outcome.action
    if action in DONE and count:
        if action in ("reject", "ban"):
            _learn(s, workspace, outcome)
        level = "success" if action in ("approve", "strong_approve") else "info"
        what = "creator" if outcome.kind == "creator" else "result"
        text_ = f"{DONE[action]} {count} {what}{'s' if count > 1 else ''} at once"
        record(s, workspace.id, "punished" if action in ("reject", "ban") else "approved", text_, level)
    emit(s, workspace.id, "creator.updated" if outcome.kind == "creator" else "entity.updated", {"ref": None})


def _learn(s: Session, workspace: Workspace, outcome: Outcome) -> None:
    if outcome.kind == "creator":
        rules.learn(s, workspace)
        return
    for entity_type in {s.get_one(Entity, lead_id).entity_type for lead_id in outcome.succeeded}:
        entity_rules.learn(s, workspace, entity_type)


def undo_all(s: Session, workspace: Workspace, before: Outcome) -> Outcome:
    """Take back what a change to a selection did, again all at once."""
    s.rollback()
    s.execute(text("BEGIN IMMEDIATE"))
    outcome = Outcome(before.kind, "undo")
    label = tags.find_tag(s, workspace.id, before.tag) if before.tag else None
    for done in reversed(before.done):
        try:
            if before.tag:
                if not label:
                    raise FeedbackError("That tag does not exist any more")
                _label(s, label, before.kind, done, before.action == "untag")
                outcome.succeeded.append(done)
            else:
                outcome.succeeded.append(take_back(s, workspace, before.kind, done).id)
        except (FeedbackError, LookupError) as exc:
            outcome.skipped.append({"id": done, "title": "", "reason": str(exc) or "Not found any more"})
    _tell(s, workspace, outcome)
    return outcome


def new_token() -> str:
    return secrets.token_urlsafe(12)
