"""Bring an approved entity into the outreach pipeline."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..db.models import CONTACT_PLATFORM, Creator, Entity
from ..learning.feedback import FeedbackError


def contact_for(s: Session, entity: Entity) -> Creator:
    """The outreach contact for this entity, made on first use.

    The pipeline, sender, inbox and do-not-contact checks all work on creator rows, so an entity gets one and goes
    through exactly the same approvals. `IS_CREATOR` keeps these rows out of creator lists and statistics.
    """
    if entity.status != "approved":
        raise FeedbackError("Approve it first")
    info = entity.contacts_json or {}
    contact = s.get(Creator, entity.contact_id) if entity.contact_id else None
    if contact is None:
        contact = Creator(
            workspace_id=entity.workspace_id,
            platform=CONTACT_PLATFORM,
            platform_id=str(entity.id),
            title=entity.title[:200],
            source_type=entity.entity_type,
            country=entity.country,
            ai_score=entity.ai_score,
            status="approved",
            stage="approved",
        )
        s.add(contact)
        s.flush()
        entity.contact_id = contact.id
    socials = info.get("socials") or {}
    contact.url = contact.url or entity.url[:400]
    contact.email = contact.email or info.get("email", "")
    contact.discord = contact.discord or info.get("discord", "")
    contact.instagram = contact.instagram or socials.get("instagram", "")[:120]
    contact.twitter = contact.twitter or socials.get("twitter", "")[:120]
    return contact
