"""Approve, reject, ban, skip and undo for entities. The one place where a decision takes effect."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import AIFeedbackRule, Creator, Entity, EntityFeedback, FraudEntry, User, Workspace
from ..discovery import fraud
from ..learning.feedback import LOCKED_STAGES, SCORES, STATUS, Action, FeedbackError
from . import rules
from .ingest import pin, prints


class EntityReason(StrEnum):
    WRONG_CATEGORY = "WRONG_CATEGORY"
    WRONG_LOCATION = "WRONG_LOCATION"
    LOW_QUALITY = "LOW_QUALITY"
    CLOSED_OR_DEAD = "CLOSED_OR_DEAD"
    TOO_BIG_OR_SMALL = "TOO_BIG_OR_SMALL"
    NO_CONTACT_INFO = "NO_CONTACT_INFO"
    DUPLICATE = "DUPLICATE"
    CUSTOM_NOTE = "CUSTOM_NOTE"


def _latest(s: Session, entity_id: int) -> EntityFeedback | None:
    return s.scalar(
        select(EntityFeedback)
        .where(EntityFeedback.entity_id == entity_id, EntityFeedback.undone.is_(False))
        .order_by(EntityFeedback.id.desc())
    )


def _revert(s: Session, entity: Entity, event: EntityFeedback) -> None:
    event.undone = True
    s.execute(delete(AIFeedbackRule).where(AIFeedbackRule.entity_id == entity.id, AIFeedbackRule.kind == "penalty"))
    s.execute(delete(FraudEntry).where(FraudEntry.entity_id == entity.id))


def _contact(s: Session, entity: Entity) -> Creator | None:
    return s.get(Creator, entity.contact_id) if entity.contact_id else None


def _blacklist(s: Session, entity: Entity, reason: str) -> None:
    """Block its details, except a domain that an approved entity also uses."""
    draft = rules.as_draft(entity)
    for p in prints(draft):
        if p.kind == "domain" and s.scalar(
            select(Entity.id)
            .where(
                Entity.workspace_id == entity.workspace_id,
                Entity.status == "approved",
                Entity.id != entity.id,
                Entity.url.contains(p.value, autoescape=True),
            )
            .limit(1)
        ):
            continue
        fraud.add(s, entity.workspace_id, p.kind, p.value, reason, entity_id=entity.id)


def grade(
    s: Session,
    workspace: Workspace,
    entity: Entity,
    action: Action,
    reason: EntityReason | None = None,
    note: str = "",
    user: User | None = None,
    alone: bool = True,
) -> EntityFeedback:
    negative, note = action in (Action.REJECT, Action.BAN), note.strip()
    if negative and reason is None:
        raise FeedbackError("Choose a reason so the AI can learn from it")
    if reason == EntityReason.CUSTOM_NOTE and not note:
        raise FeedbackError("Write a short note to go with a custom reason")
    contact = _contact(s, entity)
    if contact and contact.status == "approved" and contact.stage in LOCKED_STAGES and SCORES[action] <= 0:
        raise FeedbackError("This one is already in outreach. Move it to Declined instead.")
    previous = _latest(s, entity.id)
    if previous:
        _revert(s, entity, previous)
    event = EntityFeedback(
        workspace_id=workspace.id,
        entity_id=entity.id,
        user_id=user.id if user else None,
        action=action,
        score=SCORES[action],
        reason_code=(reason or "") if negative else "",
        note=note,
        ai_score=entity.ai_score,
        before=entity.status,
        replaced_id=previous.id if previous else None,
    )
    s.add(event)
    entity.status = STATUS[action]
    entity.reviewed_at, entity.reviewed_by = utcnow(), user.id if user else None
    if contact:
        contact.status = STATUS[action]
        contact.stage = (contact.stage or "approved") if SCORES[action] > 0 else ""
    s.flush()
    if negative:
        text = _punish(s, entity, event)
        if alone:
            rules.learn(s, workspace, entity.entity_type)
            record(s, workspace.id, "punished", f"Rejected {entity.title}: {text}", entity_id=entity.id)
    elif event.score > 0:
        if alone:
            record(s, workspace.id, "approved", f"Approved {entity.title}", "success", entity_id=entity.id)
        emit(s, workspace.id, "entity.approved", {"entity_id": entity.id})
    emit(s, workspace.id, "entity.updated", pin(entity, entity.status, f"entity:{entity.id}"))
    return event


def _punish(s: Session, entity: Entity, event: EntityFeedback) -> str:
    text = event.note or event.reason_code.replace("_", " ").lower()
    s.add(
        AIFeedbackRule(
            workspace_id=event.workspace_id,
            entity_type=entity.entity_type,
            entity_id=entity.id,
            kind="penalty",
            source="feedback",
            reason_code=event.reason_code,
            pattern=entity.title[:300],
            description=f"{entity.title}: {text}",
            meta={"weight": -event.score, "source": entity.source_plugin},
        )
    )
    s.flush()
    if event.action == Action.BAN:
        _blacklist(s, entity, text)
    return text


def undo(s: Session, workspace: Workspace, entity: Entity) -> None:
    """Back to the queue, to be looked at again."""
    event = _latest(s, entity.id)
    if not event:
        raise FeedbackError("There is no decision to undo")
    _reset(s, workspace, entity, event, "pending")


def take_back(s: Session, workspace: Workspace, entity: Entity, event: EntityFeedback) -> None:
    """Undo exactly this decision, a moment after it was made: whatever it changed is as it was before."""
    latest = _latest(s, entity.id)
    if event.undone or not latest or latest.id != event.id:
        raise FeedbackError("There is a newer decision on this one")
    _reset(s, workspace, entity, event, event.before or "pending")
    if replaced := s.get(EntityFeedback, event.replaced_id) if event.replaced_id else None:
        replaced.undone, entity.reviewed_at = False, replaced.created_at
        if replaced.score < 0:
            _punish(s, entity, replaced)


def _reset(s: Session, workspace: Workspace, entity: Entity, event: EntityFeedback, status: str) -> None:
    contact = _contact(s, entity)
    if contact and contact.stage in LOCKED_STAGES:
        raise FeedbackError("This one is already in outreach")
    _revert(s, entity, event)
    entity.status, entity.reviewed_at = status, None
    if contact:
        contact.status, contact.stage = status, "approved" if status == "approved" else ""
    emit(s, workspace.id, "entity.updated", pin(entity, status, f"entity:{entity.id}"))
