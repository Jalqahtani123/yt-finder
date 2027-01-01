"""How far everything has got, from found to answered. The Command center shows it as one strip."""

from __future__ import annotations

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.orm import Session

from ..db.models import IS_CREATOR, Creator, Entity, OutreachMessage
from ..entities import directory

CONTACTED = ("contacted", "replied", "booked")
REPLIED = ("replied", "booked")


def was_contacted() -> ColumnElement[bool]:
    sent = select(OutreachMessage.id).where(
        OutreachMessage.creator_id == Creator.id,
        OutreachMessage.direction == "out",
        OutreachMessage.sent_at.is_not(None),
    )
    return or_(Creator.stage.in_(CONTACTED), exists(sent))


def has_replied() -> ColumnElement[bool]:
    answer = select(OutreachMessage.id).where(
        OutreachMessage.creator_id == Creator.id,
        OutreachMessage.direction == "in",
        OutreachMessage.classification != "AUTO_REPLY",
    )
    return or_(Creator.stage.in_(REPLIED), exists(answer))


def pipeline(s: Session, workspace_id: int, entity_type: str) -> dict[str, int]:
    by = directory.counts(s, workspace_id).get(entity_type, {})
    found = sum(by.values())  # snoozed ones are counted beside the pending ones
    people = select(
        func.count().filter(was_contacted()).label("contacted"), func.count().filter(has_replied()).label("replied")
    ).where(Creator.workspace_id == workspace_id, Creator.status == "approved")
    if entity_type == "creator":
        people = people.where(IS_CREATOR)
    else:
        linked = select(Entity.contact_id).where(Entity.workspace_id == workspace_id, Entity.entity_type == entity_type)
        people = people.where(Creator.id.in_(linked))
    contacted, replied = s.execute(people).one()
    return {
        "found": found,
        "screened": found - by.get("filtered", 0),
        "needs_review": by.get("pending", 0),
        "approved": by.get("approved", 0),
        "contacted": contacted,
        "replied": replied,
    }
