"""Grading a creator: the single place where approvals and rejections take effect."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import AIFeedbackRule, Creator, FeedbackEvent, Query, User, Workspace
from . import bandit, rules


class Action(StrEnum):
    APPROVE = "approve"
    STRONG_APPROVE = "strong_approve"
    REJECT = "reject"
    BAN = "ban"
    SKIP = "skip"


class Reason(StrEnum):
    WRONG_LANGUAGE = "WRONG_LANGUAGE"
    WRONG_REGION = "WRONG_REGION"
    LOW_QUALITY_OR_DEAD = "LOW_QUALITY_OR_DEAD"
    WRONG_NICHE = "WRONG_NICHE"
    TOO_BIG_OR_SMALL = "TOO_BIG_OR_SMALL"
    NO_CONTACT_INFO = "NO_CONTACT_INFO"
    BAD_PROMO_FIT = "BAD_PROMO_FIT"
    CUSTOM_NOTE = "CUSTOM_NOTE"


SCORES = {Action.APPROVE: 1, Action.STRONG_APPROVE: 2, Action.REJECT: -1, Action.BAN: -3, Action.SKIP: 0}
STATUS = {
    Action.APPROVE: "approved",
    Action.STRONG_APPROVE: "approved",
    Action.REJECT: "rejected",
    Action.BAN: "banned",
    Action.SKIP: "skipped",
}
LOCKED_STAGES = {"contacted", "replied", "booked"}


class FeedbackError(ValueError):
    pass


def latest_event(s: Session, creator_id: int) -> FeedbackEvent | None:
    return s.scalar(
        select(FeedbackEvent)
        .where(FeedbackEvent.creator_id == creator_id, FeedbackEvent.undone.is_(False))
        .order_by(FeedbackEvent.id.desc())
    )


def _count(s: Session, event: FeedbackEvent, direction: int) -> None:
    query = s.get(Query, event.query_id) if event.query_id else None
    if not query or event.score == 0:
        return
    if event.score > 0:
        query.approved = max(0, query.approved + direction)
    else:
        query.rejected = max(0, query.rejected + direction)
    bandit.refresh_status(s, query)


def _revert(s: Session, event: FeedbackEvent) -> None:
    event.undone = True
    _count(s, event, -1)
    s.execute(delete(AIFeedbackRule).where(AIFeedbackRule.feedback_id == event.id))


def grade(
    s: Session,
    workspace: Workspace,
    creator: Creator,
    action: Action,
    reason: Reason | None = None,
    note: str = "",
    user: User | None = None,
) -> FeedbackEvent:
    negative = action in (Action.REJECT, Action.BAN)
    if negative and reason is None:
        raise FeedbackError("Choose a reason so the AI can learn from it")
    if reason == Reason.CUSTOM_NOTE and not note.strip():
        raise FeedbackError("Write a short note to go with a custom reason")
    if creator.status == "approved" and creator.stage in LOCKED_STAGES and SCORES[action] <= 0:
        raise FeedbackError("This creator is already in outreach. Move them to Declined instead.")
    previous = latest_event(s, creator.id)
    if previous:
        _revert(s, previous)
    event = FeedbackEvent(
        workspace_id=workspace.id,
        creator_id=creator.id,
        query_id=creator.query_id,
        user_id=user.id if user else None,
        action=action,
        score=SCORES[action],
        reason_code=(reason or "") if negative else "",
        note=note.strip(),
        ai_score=creator.ai_score,
    )
    s.add(event)
    creator.status = STATUS[action]
    creator.stage = (creator.stage or "approved") if action in (Action.APPROVE, Action.STRONG_APPROVE) else ""
    creator.reviewed_at = utcnow()
    creator.reviewed_by = user.id if user else None
    s.flush()
    _count(s, event, 1)
    if negative:
        text = (reason or "").replace("_", " ").lower()
        s.add(
            AIFeedbackRule(
                workspace_id=workspace.id,
                kind="penalty",
                source="feedback",
                reason_code=reason,
                pattern=creator.title,
                description=f"{creator.title}: {note.strip() or text}",
                creator_id=creator.id,
                feedback_id=event.id,
                meta={
                    "language": creator.spoken_language,
                    "country": creator.country,
                    "subscribers": creator.subscribers,
                    "shorts_ratio": creator.shorts_ratio,
                    "engagement_rate": creator.engagement_rate,
                    "query": creator.query.text if creator.query else "",
                    "weight": -SCORES[action],
                },
            )
        )
        s.flush()
        rules.learn(s, workspace)
        record(s, workspace.id, "punished", f"Rejected {creator.title}: {note.strip() or text}", creator_id=creator.id)
    elif event.score > 0:
        record(s, workspace.id, "approved", f"Approved {creator.title}", "success", creator_id=creator.id)
        emit(s, workspace.id, "creator.approved", {"creator_id": creator.id, "strong": event.score == 2})
    emit(s, workspace.id, "feedback", {"creator_id": creator.id, "action": action})
    if action == Action.BAN:
        emit(s, workspace.id, "creator.banned", {"creator_id": creator.id, "reason": note.strip() or text})
    return event


def undo(s: Session, workspace: Workspace, creator: Creator) -> None:
    event = latest_event(s, creator.id)
    if not event:
        raise FeedbackError("There is no decision to undo")
    if creator.stage in LOCKED_STAGES:
        raise FeedbackError("This creator is already in outreach")
    _revert(s, event)
    creator.status, creator.stage, creator.reviewed_at = "pending", "", None
    if event.action == Action.BAN:
        emit(s, workspace.id, "creator.unbanned", {"creator_id": creator.id})
    emit(s, workspace.id, "feedback", {"creator_id": creator.id, "action": "undo"})
