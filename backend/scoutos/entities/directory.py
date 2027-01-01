"""Creators and every other entity in one read-only list, backed by the `directory` view."""

from __future__ import annotations

from typing import Any

from sqlalchemy import JSON, Column, Float, Integer, MetaData, String, Table, Text, func, or_, select
from sqlalchemy.orm import Session

from ..core.clock import iso, utcnow
from ..db.models import IS_CREATOR, Creator, Entity
from ..db.types import UTCDateTime

# Its own MetaData, so migrations never mistake the view for a missing table.
directory = Table(
    "directory",
    MetaData(),
    Column("ref", String),
    Column("id", Integer),
    Column("workspace_id", Integer),
    Column("entity_type", String),
    Column("external_id", String),
    Column("title", String),
    Column("subtitle", String),
    Column("url", String),
    Column("lat", Float),
    Column("lng", Float),
    Column("city", String),
    Column("country", String),
    Column("contacts_json", JSON),
    Column("attributes_json", JSON),
    Column("ai_score", Integer),
    Column("ai_reason", Text),
    Column("source_plugin", String),
    Column("status", String),
    Column("discovered_at", UTCDateTime),
)


def _out(row: Any) -> dict[str, Any]:
    data = dict(row._mapping)
    data["contacts"], data["attributes"] = data.pop("contacts_json"), data.pop("attributes_json")
    return data | {"discovered_at": iso(row.discovered_at)}


def find(
    s: Session, workspace_id: int, text: str = "", entity_type: str = "", status: str = "", limit: int = 20
) -> list[dict[str, Any]]:
    d = directory.c
    query = select(directory).where(d.workspace_id == workspace_id)
    query = query.where(d.status == status) if status else query.where(d.status != "filtered")
    if entity_type:
        query = query.where(d.entity_type == entity_type)
    if text.strip():
        term = f"%{text.strip()}%"
        query = query.where(or_(d.title.ilike(term), d.subtitle.ilike(term), d.url.ilike(term), d.city.ilike(term)))
    return [_out(r) for r in s.execute(query.order_by(d.ai_score.desc(), d.ref).limit(limit))]


def counts(s: Session, workspace_id: int) -> dict[str, dict[str, int]]:
    """How many of each type are in each status."""
    d = directory.c
    result: dict[str, dict[str, int]] = {}
    for kind, status, n in s.execute(
        select(d.entity_type, d.status, func.count())
        .where(d.workspace_id == workspace_id)
        .group_by(d.entity_type, d.status)
    ):
        result.setdefault(kind, {})[status] = n
    for kind, n in _snoozed(s, workspace_id):  # waiting for a date, not for a decision
        mine = result.setdefault(kind, {})
        mine["pending"], mine["snoozed"] = mine.get("pending", 0) - n, n
    return result


def _snoozed(s: Session, workspace_id: int) -> list[tuple[str, int]]:
    now = utcnow()
    asleep = (
        Creator.workspace_id == workspace_id,
        IS_CREATOR,
        Creator.status == "pending",
        Creator.snoozed_until > now,
    )
    creators = s.scalar(select(func.count(Creator.id)).where(*asleep))
    others = s.execute(
        select(Entity.entity_type, func.count())
        .where(Entity.workspace_id == workspace_id, Entity.status == "pending", Entity.snoozed_until > now)
        .group_by(Entity.entity_type)
    ).all()
    return [*([("creator", creators)] if creators else []), *((kind, n) for kind, n in others)]
