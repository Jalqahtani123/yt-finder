"""A working copy of part of the data as CSV or JSON. The full backup is `transfer.py`.

Only the columns listed here can be asked for, so nothing secret can end up in a file by adding it to a model.
"""

from __future__ import annotations

import csv
import io
import json
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import batched
from typing import Any, Literal

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session, selectinload

from ..context import AppContext
from ..core.cells import safe_cell
from ..core.clock import iso
from ..db.models import (
    CONTACT_PLATFORM,
    IS_CREATOR,
    Creator,
    Entity,
    EntityFeedback,
    FeedbackEvent,
    LeadNote,
    OutreachMessage,
    PitchTemplate,
    PromoCampaign,
)
from ..leads.filters import decorate

CHUNK = 250
Dataset = Literal["creators", "entities", "outreach"]
Row = dict[str, Any]

# Group -> columns. A star marks what is chosen at first.
COLUMNS: dict[str, dict[str, str]] = {
    "creators": {
        "identity": "id name* platform* handle* url* country* language spoken_language source search found_at",
        "metrics": "subscribers* avg_views* views_per_subscriber engagement_rate* uploads_per_week shorts_share last_upload_at",
        "evaluation": "fit_score* promo_score status* integrity integrity_score why_it_fits watch_out_for filtered_reason decision_reason decision_note reviewed_at",
        "contacts": "email* other_emails discord instagram twitter",
        "outreach": "stage* last_contact_at reply quoted_price quoted_currency agreed_price",
        "notes": "tags* pinned_note* notes",
    },
    "entities": {
        "identity": "id type* name* subtitle* url* city* country* lat lng source external_id found_at",
        "metrics": "details",
        "evaluation": "fit_score* why status* filtered_reason decision_reason decision_note reviewed_at",
        "contacts": "email* phone* discord socials",
        "outreach": "stage last_contact_at reply quoted_price quoted_currency agreed_price",
        "notes": "tags* pinned_note* notes",
    },
    "outreach": {
        "identity": "id name* platform* handle url",
        "contacts": "to_email* from_email",
        "outreach": "direction* step* status* subject* body scheduled_at sent_at* reply quoted_price quoted_currency template dry_run problem created_at",
    },
}  # fmt: skip


class ExportError(ValueError):
    """Why an export is not possible. The message is safe to show."""


def columns(dataset: str) -> list[dict[str, Any]]:
    return [
        {"id": name.rstrip("*"), "group": group, "essential": name.endswith("*")}
        for group, names in COLUMNS[dataset].items()
        for name in names.split()
    ]


def checked(dataset: str, wanted: Sequence[str]) -> list[str]:
    """The wanted columns in their usual order. Without any, the essential ones."""
    known = columns(dataset)
    if unknown := set(wanted) - {c["id"] for c in known}:
        raise ExportError(f"There is no column called {sorted(unknown)[0]}")
    return [c["id"] for c in known if (c["id"] in wanted if wanted else c["essential"])]


# Rows -----------------------------------------------------------------------------------


def _said(value: Any) -> list[str]:
    return [text for text in value or [] if isinstance(text, str)]


def _outreach(s: Session, contacts: list[int]) -> dict[int, Row]:
    """What came of writing to them."""
    found: dict[int, Row] = defaultdict(dict)
    for m in s.scalars(select(OutreachMessage).where(OutreachMessage.creator_id.in_(contacts)).order_by(OutreachMessage.id)):  # fmt: skip
        row = found[m.creator_id]
        if m.sent_at:
            row["last_contact_at"] = iso(m.sent_at)
        if m.direction == "in":
            row["reply"] = m.classification.lower()
        if m.quoted_price:
            row |= {"quoted_price": m.quoted_price, "quoted_currency": m.quoted_currency}
    for creator_id, price in s.execute(
        select(PromoCampaign.creator_id, PromoCampaign.price).where(PromoCampaign.creator_id.in_(contacts))
    ):
        found[creator_id]["agreed_price"] = price
    return found


def _decisions(s: Session, table: Any, column: Any, ids: list[int]) -> dict[int, Row]:
    mine = select(column, table.reason_code, table.note).where(column.in_(ids), table.undone.is_(False))
    return {lead: {"decision_reason": code.lower(), "decision_note": note} for lead, code, note in s.execute(mine.order_by(table.id))}  # fmt: skip


def _notes(s: Session, workspace_id: int, model: type[Creator] | type[Entity], ids: list[int]) -> dict[int, Row]:
    column = LeadNote.creator_id if model is Creator else LeadNote.entity_id
    texts: dict[int, list[str]] = defaultdict(list)
    for lead, body in s.execute(select(column, LeadNote.body).where(column.in_(ids), LeadNote.body != "").order_by(LeadNote.created_at)):  # fmt: skip
        texts[lead].append(body)
    return {
        item["id"]: {"tags": [tag["name"] for tag in item["tags"]], "pinned_note": item["pinned_note"],
                     "notes": texts[item["id"]]}
        for item in decorate(s, workspace_id, model, [{"id": i} for i in ids])
    }  # fmt: skip


def _creators(s: Session, workspace_id: int, ids: list[int]) -> Iterator[Row]:
    found = select(Creator).where(Creator.id.in_(ids), Creator.workspace_id == workspace_id, IS_CREATOR)
    rows = {c.id: c for c in s.scalars(found.options(selectinload(Creator.query)))}
    talked, decided = _outreach(s, ids), _decisions(s, FeedbackEvent, FeedbackEvent.creator_id, ids)
    noted = _notes(s, workspace_id, Creator, ids)
    for c in (rows[i] for i in ids if i in rows):
        committee = c.committee or {}
        yield {
            "id": c.id, "name": c.title, "platform": c.platform, "handle": c.handle, "url": c.url, "country": c.country,
            "language": c.declared_language, "spoken_language": c.spoken_language, "source": c.source_type,
            "search": c.query.text if c.query else "", "found_at": iso(c.found_at),
            "subscribers": c.subscribers, "avg_views": round(c.avg_views), "views_per_subscriber": round(c.view_sub_ratio, 4),
            "engagement_rate": round(c.engagement_rate, 4), "uploads_per_week": round(c.uploads_per_week, 2),
            "shorts_share": round(c.shorts_ratio, 4), "last_upload_at": iso(c.last_upload_at),
            "fit_score": c.ai_score, "promo_score": c.promo_score, "status": c.status, "integrity": c.integrity_badge,
            "integrity_score": c.integrity_score, "why_it_fits": _said((committee.get("scout") or {}).get("strengths")),
            "watch_out_for": _said((committee.get("auditor") or {}).get("objections")),
            "filtered_reason": c.filtered_reason, "reviewed_at": iso(c.reviewed_at),
            "email": c.email, "other_emails": [e for e in c.emails or [] if e != c.email], "discord": c.discord,
            "instagram": c.instagram, "twitter": c.twitter, "stage": c.stage,
        } | talked.get(c.id, {}) | decided.get(c.id, {}) | noted[c.id]  # fmt: skip


def _entities(s: Session, workspace_id: int, ids: list[int]) -> Iterator[Row]:
    rows = {e.id: e for e in s.scalars(select(Entity).where(Entity.id.in_(ids), Entity.workspace_id == workspace_id))}
    contacts = [e.contact_id for e in rows.values() if e.contact_id]
    stages = dict(s.execute(select(Creator.id, Creator.stage).where(Creator.id.in_(contacts))).all())
    talked, decided = _outreach(s, contacts), _decisions(s, EntityFeedback, EntityFeedback.entity_id, ids)
    noted = _notes(s, workspace_id, Entity, ids)
    for e in (rows[i] for i in ids if i in rows):
        info = e.contacts_json or {}
        yield {
            "id": e.id, "type": e.entity_type, "name": e.title, "subtitle": e.subtitle, "url": e.url, "city": e.city,
            "country": e.country, "lat": e.lat, "lng": e.lng, "source": e.source_plugin, "external_id": e.external_id,
            "found_at": iso(e.discovered_at), "details": e.attributes_json or {}, "fit_score": e.ai_score,
            "why": e.ai_reason, "status": e.status, "filtered_reason": e.filtered_reason,
            "reviewed_at": iso(e.reviewed_at), "email": info.get("email") or "", "phone": info.get("phone") or "",
            "discord": info.get("discord") or "", "socials": info.get("socials") or {},
            "stage": stages.get(e.contact_id, ""),
        } | talked.get(e.contact_id or 0, {}) | decided.get(e.id, {}) | noted[e.id]  # fmt: skip


def _messages(s: Session, workspace_id: int, ids: list[int]) -> Iterator[Row]:
    found = select(OutreachMessage).where(OutreachMessage.id.in_(ids), OutreachMessage.workspace_id == workspace_id)
    rows = {m.id: m for m in s.scalars(found.options(selectinload(OutreachMessage.creator)))}
    names = dict(s.execute(select(PitchTemplate.id, PitchTemplate.name).filter_by(workspace_id=workspace_id)).all())
    for m in (rows[i] for i in ids if i in rows):
        c = m.creator
        yield {
            "id": m.id, "name": c.title, "platform": c.source_type if c.platform == CONTACT_PLATFORM else c.platform,
            "handle": c.handle, "url": c.url, "to_email": m.to_email, "from_email": m.from_email,
            "direction": m.direction, "step": m.step, "status": m.status, "subject": m.subject, "body": m.body,
            "scheduled_at": iso(m.scheduled_at), "sent_at": iso(m.sent_at), "reply": m.classification.lower(),
            "quoted_price": m.quoted_price, "quoted_currency": m.quoted_currency,
            "template": names.get(m.template_id, ""), "dry_run": m.dry_run, "problem": m.error,
            "created_at": iso(m.created_at),
        }  # fmt: skip


READ: dict[str, Callable[[Session, int, list[int]], Iterator[Row]]] = {
    "creators": _creators,
    "entities": _entities,
    "outreach": _messages,
}
MODEL: dict[str, Any] = {"creators": Creator, "entities": Entity, "outreach": OutreachMessage}


# The file -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Plan:
    """What goes into the file. Made while mistakes can still be answered with a proper error."""

    workspace_id: int
    dataset: Dataset
    ids: list[int]
    columns: list[str]
    format: Literal["csv", "json"] = "csv"
    excel_bom: bool = True
    pretty: bool = False
    name: str = ""


def ids_of(s: Session, dataset: str, where: Sequence[ColumnElement[bool]], order: Sequence[Any]) -> list[int]:
    return list(s.scalars(select(MODEL[dataset].id).where(*where).order_by(*order)))


def rows(s: Session, plan: Plan, ids: list[int]) -> Iterator[Row]:
    for row in READ[plan.dataset](s, plan.workspace_id, ids):
        yield {name: row.get(name) for name in plan.columns}


def _flat(value: Any) -> Any:
    if isinstance(value, dict):
        value = [f"{key}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for key, v in value.items()]
    if isinstance(value, list):
        return "; ".join(map(str, value))
    if isinstance(value, bool):
        return "yes" if value else "no"
    return "" if value is None else value


def stream(ctx: AppContext, plan: Plan) -> Iterator[bytes]:
    """250 rows at a time, each from a short read of its own, so a large export neither fills the memory nor keeps the
    write-ahead log from being emptied."""
    chunks = (list(ids) for ids in batched(plan.ids, CHUNK))
    if plan.format == "csv":
        yield from _csv(ctx, plan, chunks)
    else:
        yield from _json(ctx, plan, chunks)


def _csv(ctx: AppContext, plan: Plan, chunks: Iterator[list[int]]) -> Iterator[bytes]:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(plan.columns)
    yield (("\ufeff" if plan.excel_bom else "") + out.getvalue()).encode()
    for ids in chunks:
        out.seek(0)
        out.truncate()
        with ctx.db.session() as s:
            writer.writerows([safe_cell(_flat(value)) for value in row.values()] for row in rows(s, plan, ids))
        yield out.getvalue().encode()


def _json(ctx: AppContext, plan: Plan, chunks: Iterator[list[int]]) -> Iterator[bytes]:
    between = "[\n" if plan.pretty else "["
    for ids in chunks:
        texts = []
        with ctx.db.session() as s:
            for row in rows(s, plan, ids):
                text = json.dumps(row, ensure_ascii=False, indent=2 if plan.pretty else None)
                texts.append("  " + text.replace("\n", "\n  ") if plan.pretty else text)
        if texts:
            yield (between + (",\n" if plan.pretty else ",").join(texts)).encode()
            between = ",\n" if plan.pretty else ","
    yield ("[]\n" if between[0] == "[" else "\n]\n" if plan.pretty else "]\n").encode()


def file_name(dataset: str, format: str, now: datetime) -> str:
    return f"scoutos-{dataset}-{now:%Y-%m-%d}.{format}"
