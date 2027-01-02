"""Conditions both queues share, for creators and for every other kind of find."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from fastapi import Depends, Query
from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..db.models import IS_CREATOR, Creator, Entity, EntityTag, LeadNote, Tag

Lead = Creator | Entity
Contact = Literal["", "email", "chat", "missing"]
Notes = Literal["", "any", "pinned"]
UNTAGGED = "none"
# `all` and `screened` are for looking back: everything ever found, and what got past the filters.
STATUSES = ("pending", "approved", "rejected", "banned", "skipped", "filtered", "screened", "all")
Status = Literal["pending", "approved", "rejected", "banned", "skipped", "filtered", "screened", "all"]


@dataclass
class LeadQuery:
    min_score: int = 0
    contact: Contact = ""
    tags: list[str] = field(default_factory=list)
    notes: Notes = ""
    snoozed: bool = False


def _lead_query(
    min_score: int = Query(0, ge=0, le=100),
    contact: Contact = "",
    tag: list[str] = Query([], max_length=20),
    notes: Notes = "",
    snoozed: bool = False,
) -> LeadQuery:
    return LeadQuery(min_score, contact, tag, notes, snoozed)


Leads = Annotated[LeadQuery, Depends(_lead_query)]


def own(table: type[LeadNote] | type[EntityTag], model: type[Lead]) -> ColumnElement[bool]:
    """Joins a note or tag to the creator or entity it is on."""
    return table.creator_id == Creator.id if model is Creator else table.entity_id == Entity.id


def has_email(model: type[Lead]) -> ColumnElement[bool]:
    return Creator.email != "" if model is Creator else Entity.contacts_json["email"].as_string() != ""


def has_chat(model: type[Lead]) -> ColumnElement[bool]:
    """Another way in than email: Discord, or for a place its phone number."""
    if model is Creator:
        return Creator.discord != ""
    return or_(*(Entity.contacts_json[key].as_string() != "" for key in ("phone", "discord")))


def awake(model: type[Lead]) -> ColumnElement[bool]:
    return or_(model.snoozed_until.is_(None), model.snoozed_until <= utcnow())


def by_status(model: type[Lead], status: Status) -> list[ColumnElement[bool]]:
    if status == "all":
        return []
    return [model.status != "filtered"] if status == "screened" else [model.status == status]


def conditions(model: type[Lead], workspace_id: int, status: Status, q: LeadQuery) -> list[ColumnElement[bool]]:
    where = by_status(model, status)
    if q.snoozed:
        where.append(model.snoozed_until > utcnow())
    elif status == "pending":
        where.append(awake(model))
    if q.min_score:
        where.append(model.ai_score >= q.min_score)
    if q.contact:
        email, chat = has_email(model), has_chat(model)
        where.append({"email": email, "chat": chat, "missing": and_(~email, ~chat)}[q.contact])
    if q.notes:
        mine = select(LeadNote.id).where(
            LeadNote.workspace_id == workspace_id, own(LeadNote, model), LeadNote.body != ""
        )
        where.append(exists(mine.where(LeadNote.pinned) if q.notes == "pinned" else mine))
    if q.tags:
        tagged = select(EntityTag.id).where(own(EntityTag, model))
        named = [tag for tag in q.tags if tag != UNTAGGED]
        options = [~exists(tagged)] if UNTAGGED in q.tags else []
        if named:
            options.append(exists(tagged.join(Tag, Tag.id == EntityTag.tag_id).where(Tag.slug.in_(named))))
        where.append(or_(*options))
    return where


def _like(*columns: Any, text: str) -> ColumnElement[bool]:
    return or_(*(column.ilike(f"%{text.strip()}%") for column in columns))


def creators_where(
    workspace_id: int,
    status: Status,
    q: LeadQuery,
    search: str = "",
    platform: Sequence[str] = (),
    integrity: Sequence[str] = (),
) -> list[ColumnElement[bool]]:
    """Exactly what the review queue lists, also for an export of it."""
    where = [Creator.workspace_id == workspace_id, IS_CREATOR, *conditions(Creator, workspace_id, status, q)]
    if platform:
        where.append(Creator.platform.in_(platform))
    if integrity:
        where.append(Creator.integrity_badge.in_(integrity))
    if search.strip():
        where.append(_like(Creator.title, Creator.handle, Creator.email, text=search))
    return where


def entities_where(
    workspace_id: int,
    status: Status,
    q: LeadQuery,
    type: str = "",
    search: str = "",
    city: str = "",
    country: str = "",
    source: str = "",
    platform: Sequence[str] = (),
    attributes: Sequence[str] = (),
) -> list[ColumnElement[bool]]:
    where = [Entity.workspace_id == workspace_id, *conditions(Entity, workspace_id, status, q)]
    if type:
        where.append(Entity.entity_type == type)
    if search.strip():
        email = Entity.contacts_json["email"].as_string()
        where.append(_like(Entity.title, Entity.subtitle, Entity.url, email, text=search))
    if city:
        where.append(func.lower(Entity.city) == city.lower())
    if country:
        where.append(Entity.country == country.upper())
    if finders := [*platform, *([source] if source else [])]:
        where.append(Entity.source_plugin.in_(finders))
    for attribute in attributes:
        key, _, value = attribute.partition("=")
        where.append(func.lower(Entity.attributes_json[key].as_string()) == value.lower())
    return where


SORTS: dict[type[Lead], dict[str, Any]] = {
    Creator: {"score": Creator.ai_score, "promo": Creator.promo_score, "newest": Creator.found_at,
              "subscribers": Creator.subscribers},
    Entity: {"score": Entity.ai_score, "newest": Entity.discovered_at, "title": func.lower(Entity.title)},
}  # fmt: skip


def order_by(model: type[Lead], sort: str, reverse: bool = False) -> tuple[Any, Any]:
    """The most first. Names start with A instead."""
    column = SORTS[model][sort]
    return column.asc() if reverse != (sort == "title") else column.desc(), model.id.desc()


def decorate_contacts(s: Session, workspace_id: int, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The same for the outreach pipeline. There, a place or business is a contact that stands for its entity."""
    ids = [item["id"] for item in items]
    owners = dict(s.execute(select(Entity.contact_id, Entity.id).where(Entity.contact_id.in_(ids))).all())
    for item in items:
        item["ref"] = f"entity:{owners[item['id']]}" if item["id"] in owners else f"creator:{item['id']}"
    decorate(s, workspace_id, Creator, [item for item in items if item["id"] not in owners])
    extras = decorate(s, workspace_id, Entity, [{"id": entity} for entity in owners.values()])
    found = {extra.pop("id"): extra for extra in extras}
    for item in items:
        if item["id"] in owners:
            item |= found[owners[item["id"]]]
    return items


def decorate(s: Session, workspace_id: int, model: type[Lead], items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Add tags, the pinned takeaway and the number of notes, in two queries for any page size."""
    column = "creator_id" if model is Creator else "entity_id"
    ids = [item["id"] for item in items]
    tags: dict[int, list[dict[str, Any]]] = {}
    for lead, slug, name, tone in s.execute(
        select(getattr(EntityTag, column), Tag.slug, Tag.name, Tag.tone)
        .join(Tag, Tag.id == EntityTag.tag_id)
        .where(Tag.workspace_id == workspace_id, getattr(EntityTag, column).in_(ids))
        .order_by(Tag.name)
    ):
        tags.setdefault(lead, []).append({"slug": slug, "name": name, "tone": tone})
    counts: dict[int, int] = {}
    pinned: dict[int, str] = {}
    for lead, body, is_pinned in s.execute(
        select(getattr(LeadNote, column), LeadNote.body, LeadNote.pinned)
        .where(LeadNote.workspace_id == workspace_id, getattr(LeadNote, column).in_(ids), LeadNote.body != "")
        .order_by(LeadNote.updated_at)
    ):
        counts[lead] = counts.get(lead, 0) + 1
        if is_pinned:
            pinned[lead] = body
    for item in items:
        key = item["id"]
        item |= {"tags": tags.get(key, []), "notes": counts.get(key, 0), "pinned_note": pinned.get(key, "")}
    return items
