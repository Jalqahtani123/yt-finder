"""Chosen columns of chosen rows, as a file."""

from __future__ import annotations

import secrets
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..core.clock import utcnow
from ..core.deps import Current, Viewer
from ..core.undo import Recent
from ..db.models import IS_CREATOR, Creator, Entity, OutreachMessage
from ..leads.filters import Contact, LeadQuery, Notes, Status, creators_where, entities_where, order_by
from ..ops import exports
from ..ops.exports import ExportError, Plan

router = APIRouter(prefix="/api/exports", tags=["exports"])
MOST_IDS = 5000
TYPES = {"csv": "text/csv; charset=utf-8", "json": "application/json"}


class _Filters(BaseModel):
    """The same names as in the lists. An unknown one is refused, as the file would hold more than was asked for."""

    model_config = ConfigDict(extra="forbid")
    status: Status = "all"
    min_score: int = Field(0, ge=0, le=100)
    contact: Contact = ""
    tag: list[str] = Field([], max_length=20)
    notes: Notes = ""
    snoozed: bool = False
    search: str = Field("", max_length=100)
    platform: list[str] = Field([], max_length=20)
    reverse: bool = False

    def query(self) -> LeadQuery:
        return LeadQuery(self.min_score, self.contact, self.tag, self.notes, self.snoozed)


class CreatorFilters(_Filters):
    integrity: list[str] = Field([], max_length=3)
    sort: Literal["score", "promo", "newest", "subscribers"] = "score"


class EntityFilters(_Filters):
    type: str = Field("", max_length=20)
    city: str = Field("", max_length=120)
    country: str = Field("", max_length=2)
    source: str = Field("", max_length=60)
    attr: list[Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}=.{1,200}$")]] = Field([], max_length=10)
    sort: Literal["score", "newest", "title"] = "score"


class ExportIn(BaseModel):
    dataset: exports.Dataset
    format: Literal["csv", "json"] = "csv"
    scope: Literal["selected", "filtered", "all"] = "all"
    ids: list[int] = Field([], max_length=MOST_IDS)  # for the outreach log, those that were written to
    filters: dict[str, Any] = Field(default_factory=dict, max_length=30)
    columns: list[str] = Field([], max_length=60)
    excel_bom: bool = True
    pretty: bool = False


def _rows(c: Current, body: ExportIn) -> list[int]:
    chosen = body.ids if body.scope == "selected" else None
    if body.scope == "selected" and not body.ids:
        raise HTTPException(422, "Select something first")
    if body.scope == "filtered" and body.dataset == "outreach":
        raise HTTPException(422, "The outreach log has no filters. Choose the leads instead")
    if body.dataset == "outreach":
        where = [OutreachMessage.workspace_id == c.ws]
        if chosen is not None:
            where.append(OutreachMessage.creator_id.in_(chosen))
        return exports.ids_of(c.db, body.dataset, where, [OutreachMessage.id])
    model = Creator if body.dataset == "creators" else Entity
    if chosen is not None:
        mine = [model.workspace_id == c.ws, model.id.in_(chosen), *([IS_CREATOR] if model is Creator else [])]
        found = set(exports.ids_of(c.db, body.dataset, mine, [model.id]))
        return [i for i in dict.fromkeys(chosen) if i in found]  # in the order they were shown
    given = body.filters if body.scope == "filtered" else {}
    if model is Creator:
        f = CreatorFilters.model_validate(given)
        where = creators_where(c.ws, f.status, f.query(), f.search, f.platform, f.integrity)
    else:
        f = EntityFilters.model_validate(given)
        where = entities_where(c.ws, f.status, f.query(), f.type, f.search, f.city, f.country, f.source, f.platform, f.attr)  # fmt: skip
    return exports.ids_of(c.db, body.dataset, where, order_by(model, f.sort, f.reverse))


def _plan(c: Current, body: ExportIn, every_column: bool = False) -> Plan:
    try:
        ids = _rows(c, body)
        names = [x["id"] for x in exports.columns(body.dataset)] if every_column else exports.checked(body.dataset, body.columns)  # fmt: skip
    except ValidationError as exc:
        raise HTTPException(422, "One of the filters is not known") from exc
    except ExportError as exc:
        raise HTTPException(422, str(exc)) from exc
    name = exports.file_name(body.dataset, body.format, utcnow())
    return Plan(c.ws, body.dataset, ids, names, body.format, body.excel_bom, body.pretty, name)


def _send(c: Current, plan: Plan, scope: str) -> StreamingResponse:
    c.audit("export.create", plan.dataset, None, rows=len(plan.ids), scope=scope, format=plan.format, columns=plan.columns)  # fmt: skip
    c.db.commit()
    headers = {"Content-Disposition": f'attachment; filename="{plan.name}"', "Cache-Control": "no-store"}
    return StreamingResponse(exports.stream(c.ctx, plan), media_type=TYPES[plan.format], headers=headers)


@router.post("/preview")
def preview(body: ExportIn, c: Viewer) -> dict[str, Any]:
    """The first three rows with every column, so that columns can be chosen without asking again."""
    plan = _plan(c, body, every_column=True)
    return {"total": len(plan.ids), "columns": exports.columns(body.dataset), "rows": list(exports.rows(c.db, plan, plan.ids[:3]))}  # fmt: skip


@router.post("/stream")
def stream(body: ExportIn, c: Viewer) -> StreamingResponse:
    return _send(c, _plan(c, body), body.scope)


def _ready(c: Current) -> Recent:
    return c.ctx.services.setdefault("exports", Recent(300, 50))


@router.post("/prepare")
def prepare(body: ExportIn, c: Viewer) -> dict[str, Any]:
    """The same as a link, so that the browser can save it like any other download, straight to the disk."""
    plan, token = _plan(c, body), secrets.token_urlsafe(18)
    _ready(c).put((c.ws, c.user.id, token), (plan, body.scope))
    return {"token": token, "name": plan.name, "total": len(plan.ids)}


@router.get("/file/{token}")
def download(token: str, c: Viewer) -> StreamingResponse:
    found = _ready(c).look((c.ws, c.user.id, token))
    if not found:
        raise HTTPException(404, "This download has expired. Export again")
    return _send(c, *found)
