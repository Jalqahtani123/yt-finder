"""Everything ScoutOS finds, whatever its type: lists, map pins, review and outreach."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, func, or_, select

from ..core.clock import iso
from ..core.deps import Reviewer, Viewer
from ..db.models import Creator, Entity
from ..entities import directory
from ..entities.contact import contact_for
from ..entities.review import EntityReason, grade, undo
from ..entities.schemas import EntityType
from ..entities.scoring import entity_parts
from ..entities.types import describe
from ..leads.filters import Leads, Status, by_status, conditions, decorate
from ..leads.timeline import timeline
from ..learning.feedback import Action, FeedbackError
from ..outreach.pitch import PitchError, create_draft

router = APIRouter(prefix="/api/entities", tags=["entities"])
SORTS = {"score": Entity.ai_score, "newest": Entity.discovered_at, "title": func.lower(Entity.title)}
MAX_PINS = 5000
_FIELDS = (
    "id", "entity_type", "external_id", "title", "subtitle", "url", "lat", "lng", "city", "country", "ai_score",
    "ai_reason", "scored_by", "source_plugin", "status", "filtered_reason", "run_id", "contact_id",
)  # fmt: skip


def entity_out(e: Entity) -> dict[str, Any]:
    return {f: getattr(e, f) for f in _FIELDS} | {
        "ref": f"entity:{e.id}",
        "score_parts": entity_parts(e),
        "snoozed_until": iso(e.snoozed_until),
        "contacts": e.contacts_json,
        "attributes": e.attributes_json,
        "discovered_at": iso(e.discovered_at),
        "updated_at": iso(e.updated_at),
        "reviewed_at": iso(e.reviewed_at),
    }


def plugin_schemas(c: Viewer) -> list[dict[str, Any]]:
    service = c.ctx.services.get("plugins")
    return service.entity_schemas(c.db, c.workspace) if service else []


@router.get("/types")
def types(c: Viewer) -> list[dict[str, Any]]:
    """Each type with its counts per status and the fields to show for it."""
    return describe(directory.counts(c.db, c.ws), plugin_schemas(c))


@router.get("/search")
def search(c: Viewer, q: str = Query(min_length=2, max_length=100), type: str = "") -> list[dict[str, Any]]:
    """Creators and entities together, best first."""
    return directory.find(c.db, c.ws, q, entity_type=type, limit=8)


Attribute = Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}=.{1,200}$")]


def _filters(
    c: Viewer,
    entity_type: str,
    search: str = "",
    city: str = "",
    country: str = "",
    source: str = "",
    attributes: list[str] | None = None,
) -> list[ColumnElement[bool]]:
    where: list[ColumnElement[bool]] = [Entity.workspace_id == c.ws]
    if entity_type:
        where.append(Entity.entity_type == entity_type)
    if search.strip():
        term = f"%{search.strip()}%"
        email = Entity.contacts_json["email"].as_string()
        where.append(
            or_(Entity.title.ilike(term), Entity.subtitle.ilike(term), Entity.url.ilike(term), email.ilike(term))
        )
    if city:
        where.append(func.lower(Entity.city) == city.lower())
    if country:
        where.append(Entity.country == country.upper())
    if source:
        where.append(Entity.source_plugin == source)
    for attribute in attributes or []:
        key, _, value = attribute.partition("=")
        where.append(func.lower(Entity.attributes_json[key].as_string()) == value.lower())
    return where


@router.get("")
def list_entities(
    c: Viewer,
    q: Leads,
    type: EntityType,
    status: Status = "pending",
    sort: Literal["score", "newest", "title"] = "score",
    reverse: bool = False,
    search: str = Query("", max_length=100),
    city: str = Query("", max_length=120),
    country: str = Query("", max_length=2),
    source: str = Query("", max_length=60),
    platform: list[str] = Query([], max_length=20),
    attribute: str = Query("", pattern=r"^[a-z0-9_]{0,40}$"),
    value: str = Query("", max_length=200),
    attr: list[Attribute] = Query([], max_length=10),
    limit: int = Query(30, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    attributes = [*attr, *([f"{attribute}={value}"] if attribute and value else [])]
    where = [*_filters(c, type, search, city, country, source, attributes), *conditions(Entity, c.ws, status, q)]
    if platform:
        where.append(Entity.source_plugin.in_(platform))
    up = reverse != (sort == "title")  # names start with A, everything else with the most
    order = SORTS[sort].asc() if up else SORTS[sort].desc()
    rows = c.db.scalars(select(Entity).where(*where).order_by(order, Entity.id.desc()).limit(limit).offset(offset))
    return {
        "items": decorate(c.db, c.ws, Entity, [entity_out(r) for r in rows]),
        "total": c.db.scalar(select(func.count(Entity.id)).where(*where)),
        "counts": directory.counts(c.db, c.ws).get(type, {}),
    }


@router.get("/facets")
def facets(c: Viewer, type: EntityType, status: Status = "pending") -> dict[str, list[dict[str, Any]]]:
    """The values worth filtering by: cities, countries, finders and the fields a plugin marks as filters."""
    mine = (Entity.workspace_id == c.ws, Entity.entity_type == type, *by_status(Entity, status))
    keys = [f["key"] for t in types(c) if t["type"] == type for f in t["fields"] if f.get("filter")]
    columns: dict[str, Any] = {"city": Entity.city, "country": Entity.country, "source": Entity.source_plugin}
    columns |= {f"attr.{k}": Entity.attributes_json[k].as_string() for k in keys[:4]}
    result = {}
    for name, column in columns.items():
        count = func.count()
        rows = c.db.execute(select(column, count).where(*mine).group_by(column).order_by(count.desc()).limit(40))
        found = [{"value": v, "count": n} for v, n in rows if v and not str(v).startswith("[")]
        if len(found) > 1:
            result[name] = found
    return result


@router.get("/map")
def pins(
    c: Viewer,
    q: Leads,
    type: str = Query("", max_length=20),
    status: list[Status] = Query(["pending", "approved", "rejected", "banned"]),
    search: str = Query("", max_length=100),
) -> dict[str, Any]:
    """Everything with a position, as small rows. The best 5,000 if there are more."""
    where = [*_filters(c, type, search), *conditions(Entity, c.ws, "all", q)]
    where += [Entity.lat.is_not(None), Entity.status.in_(status)]
    e = Entity
    rows = c.db.execute(
        select(e.id, e.entity_type, e.title, e.subtitle, e.city, e.lat, e.lng, e.status, e.ai_score, Creator.stage)
        .outerjoin(Creator, Creator.id == e.contact_id)
        .where(*where)
        .order_by(e.ai_score.desc())
        .limit(MAX_PINS)
    )
    keys = ("id", "entity_type", "title", "subtitle", "city", "lat", "lng", "status", "score", "stage")
    items = [dict(zip(keys, row, strict=True)) | {"ref": f"entity:{row[0]}", "stage": row[-1] or ""} for row in rows]
    total = c.db.scalar(select(func.count(e.id)).where(*where)) if len(items) == MAX_PINS else len(items)
    return {"items": items, "total": total}


@router.get("/{entity_id}")
def get_entity(entity_id: int, c: Viewer) -> dict[str, Any]:
    return decorate(c.db, c.ws, Entity, [entity_out(c.get(Entity, entity_id))])[0]


@router.get("/{entity_id}/timeline")
def entity_timeline(
    entity_id: int,
    c: Viewer,
    kind: Literal["", "decisions", "browser", "outreach", "notes", "checks"] = "",
    cursor: str = Query("", max_length=40),
    oldest: bool = False,
    limit: int = Query(100, ge=1, le=200),
) -> dict[str, Any]:
    """What happened to this find, newest first unless asked otherwise."""
    return timeline(c.db, c.get(Entity, entity_id), kind, cursor, limit, oldest)


class ReviewIn(BaseModel):
    action: Action
    reason: EntityReason | None = None
    note: str = Field("", max_length=500)


@router.post("/{entity_id}/feedback")
def review(entity_id: int, body: ReviewIn, c: Reviewer) -> dict[str, Any]:
    row = c.get(Entity, entity_id)
    try:
        event = grade(c.db, c.workspace, row, body.action, body.reason, body.note, c.user)
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit(f"entity.{body.action}", row.entity_type, row.id, reason=body.reason, note=body.note)
    c.db.commit()
    return entity_out(row) | {"event_id": event.id}


@router.post("/{entity_id}/undo")
def undo_review(entity_id: int, c: Reviewer) -> dict[str, Any]:
    row = c.get(Entity, entity_id)
    try:
        undo(c.db, c.workspace, row)
    except FeedbackError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit("entity.undo", row.entity_type, row.id)
    c.db.commit()
    return entity_out(row)


@router.post("/{entity_id}/draft", status_code=201)
def draft(entity_id: int, c: Reviewer) -> dict[str, int]:
    """Write a first email for an approved entity. It waits in Outreach until a person approves it."""
    row = c.get(Entity, entity_id)
    try:
        contact_id = contact_for(c.db, row).id
        c.audit("outreach.draft", row.entity_type, row.id)
        c.db.commit()  # writing the email may call an AI, so no transaction stays open
        return {"creator_id": contact_id, "message_id": create_draft(c.ctx, c.workspace, contact_id)}
    except (FeedbackError, PitchError) as exc:
        raise HTTPException(409, str(exc)) from exc
