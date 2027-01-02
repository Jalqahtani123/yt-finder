"""The outreach pipeline: board, drafts, approval, replies, templates and negotiation."""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..core.cells import safe_cell
from ..core.clock import iso, utcnow
from ..core.deps import Reviewer, Viewer
from ..core.events import emit
from ..db.models import CONTACT_PLATFORM, Creator, DNCEntry, OutreachMessage, PitchTemplate, PromoCampaign
from ..integrations.registry import PROVIDERS
from ..leads.filters import decorate_contacts
from ..leads.pipeline import CONTACTED, REPLIED
from ..outreach import ab, inbox, sender
from ..outreach.negotiation import advise, fair_price, rate_card
from ..outreach.pitch import PLACEHOLDERS, PitchError, create_draft, rewrite, unknown_placeholders, variables
from ..outreach.stages import STAGES, StageError, set_stage
from ..outreach.windows import next_slot, zone_name
from ..promo.booking import book
from .serializers import creator_brief

router = APIRouter(prefix="/api/outreach", tags=["outreach"])
MESSAGE_FIELDS = (
    "id", "creator_id", "template_id", "direction", "step", "to_email", "from_email", "subject", "body", "status",
    "dry_run", "classification", "classification_confidence", "quoted_price", "quoted_currency", "error",
)  # fmt: skip


def message_out(m: OutreachMessage) -> dict[str, Any]:
    dates = {f: iso(getattr(m, f)) for f in ("scheduled_at", "sent_at", "approved_at", "created_at")}
    return {f: getattr(m, f) for f in MESSAGE_FIELDS} | dates


def _quote(messages: list[OutreachMessage]) -> dict[str, Any] | None:
    latest = next((m for m in reversed(messages) if m.quoted_price), None)
    return {"price": latest.quoted_price, "currency": latest.quoted_currency} if latest else None


@router.get("")
def board(c: Viewer) -> dict[str, Any]:
    creators = c.db.scalars(
        select(Creator)
        .where(Creator.workspace_id == c.ws, Creator.status == "approved")
        .order_by(Creator.ai_score.desc())
    ).all()
    threads: dict[int, list[OutreachMessage]] = {}
    for m in c.db.scalars(select(OutreachMessage).filter_by(workspace_id=c.ws).order_by(OutreachMessage.id)):
        threads.setdefault(m.creator_id, []).append(m)
    promos = {p.creator_id: p for p in c.db.scalars(select(PromoCampaign).filter_by(workspace_id=c.ws))}
    items = []
    for row in creators:
        messages = threads.get(row.id, [])
        replies = [m for m in messages if m.direction == "in"]
        waiting = next((m for m in messages if m.status == "queued"), None)
        failed = messages[-1] if messages and messages[-1].status == "failed" else None
        promo = promos.get(row.id)
        answered = row.stage in REPLIED or any(m.classification != "AUTO_REPLY" for m in replies)
        written = row.stage in CONTACTED or any(m.direction == "out" and m.sent_at for m in messages)
        items.append(
            creator_brief(row)
            | {
                "stage": row.stage or "approved",
                "reply": replies[-1].classification if replies else "",
                "quote": _quote(messages),
                "next_send_at": iso(waiting.scheduled_at) if waiting else None,
                "last_contact_at": iso(max((m.sent_at for m in messages if m.sent_at), default=None)),
                "problem": failed.error if failed else "",
                "price": promo.price if promo else None,
                "contacted": written,
                "replied": answered,
            }
        )
    return {
        "stages": STAGES,
        "items": decorate_contacts(c.db, c.ws, items),
        "enabled": c.ctx.flag(c.workspace, "outreach_enabled"),
        "simulated": sender.simulating(c.ctx, c.workspace),
        "email_provider": c.ctx.store.active_email(c.db, c.workspace),
    }


@router.get("/export")
def export(c: Viewer, format: Literal["csv", "json"] = "csv") -> Response:
    rows = [
        {
            "name": i["title"], "platform": i["platform"], "handle": i["handle"], "url": i["url"],
            "email": i["email"], "country": i["country"], "subscribers": i["subscribers"],
            "avg_views": round(i["avg_views"]), "ai_score": i["ai_score"], "stage": i["stage"], "reply": i["reply"],
            "quoted_price": (i["quote"] or {}).get("price"), "quoted_currency": (i["quote"] or {}).get("currency"),
            "agreed_price": i["price"], "last_contact_at": i["last_contact_at"],
        }
        for i in board(c)["items"]
    ]  # fmt: skip
    name = f"scoutos-outreach-{utcnow():%Y-%m-%d}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{name}"'}
    if format == "json":
        return Response(json.dumps(rows, indent=2, ensure_ascii=False), media_type="application/json", headers=headers)
    out = io.StringIO()
    if rows:
        writer = csv.DictWriter(out, rows[0])
        writer.writeheader()
        writer.writerows({k: safe_cell(v) for k, v in r.items()} for r in rows)
    return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


# Templates -------------------------------------------------------------------------


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    kind: Literal["initial", "followup_1", "followup_2", "general"] = "initial"
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=10, max_length=5000)
    active: bool = True


def _checked(body: TemplateIn) -> dict[str, Any]:
    if unknown := unknown_placeholders(body.subject, body.body):
        raise HTTPException(422, f"Unknown placeholder: {unknown[0]}")
    return body.model_dump()


@router.get("/templates")
def templates(c: Viewer) -> dict[str, Any]:
    rows = c.db.scalars(select(PitchTemplate).filter_by(workspace_id=c.ws).order_by(PitchTemplate.id)).all()
    chances = ab.win_chances([t for t in rows if t.kind == "initial"])
    return {"items": [ab.template_out(t, chances.get(t.id)) for t in rows], "placeholders": PLACEHOLDERS}


@router.post("/templates", status_code=201)
def add_template(body: TemplateIn, c: Reviewer) -> dict[str, Any]:
    row = PitchTemplate(workspace_id=c.ws, **_checked(body))
    c.db.add(row)
    c.db.flush()
    c.audit("template.create", "template", row.id)
    c.db.commit()
    return ab.template_out(row)


@router.put("/templates/{template_id}")
def edit_template(template_id: int, body: TemplateIn, c: Reviewer) -> dict[str, Any]:
    row, values = c.get(PitchTemplate, template_id), _checked(body)
    if row.sends and (values["subject"], values["body"]) != (row.subject, row.body):
        row.sends = row.replies = row.positives = 0  # results belong to the text that earned them
    for key, value in values.items():
        setattr(row, key, value)
    c.audit("template.update", "template", row.id)
    c.db.commit()
    return ab.template_out(row)


@router.delete("/templates/{template_id}", status_code=204)
def delete_template(template_id: int, c: Reviewer) -> None:
    row = c.get(PitchTemplate, template_id)
    c.audit("template.delete", "template", row.id, name=row.name)
    c.db.delete(row)
    c.db.commit()


# Do not contact --------------------------------------------------------------------


class DNCIn(BaseModel):
    value: str = Field(min_length=4, max_length=200, pattern=r"^\S*@[^@\s]+\.[^@\s]+$")
    reason: str = Field("", max_length=200)


@router.get("/dnc")
def dnc(c: Viewer) -> list[dict[str, Any]]:
    rows = c.db.scalars(select(DNCEntry).filter_by(workspace_id=c.ws).order_by(DNCEntry.id.desc()).limit(500))
    return [{"id": r.id, "value": r.value, "reason": r.reason, "created_at": iso(r.created_at)} for r in rows]


@router.post("/dnc", status_code=204)
def add_dnc(body: DNCIn, c: Reviewer) -> None:
    sender.block(c.db, c.ws, body.value, body.reason or "Added by hand")
    c.audit("dnc.create", "dnc", None, value=body.value.lower())
    c.db.commit()


@router.delete("/dnc/{entry_id}", status_code=204)
def delete_dnc(entry_id: int, c: Reviewer) -> None:
    row = c.get(DNCEntry, entry_id)
    c.audit("dnc.delete", "dnc", row.id, value=row.value)
    c.db.delete(row)
    c.db.commit()


# Messages --------------------------------------------------------------------------


class MessagePatch(BaseModel):
    to_email: str | None = Field(None, max_length=200)
    subject: str | None = Field(None, min_length=1, max_length=300, pattern=r"^[^\r\n]+$")
    body: str | None = Field(None, min_length=1, max_length=10_000)


class ApproveIn(BaseModel):
    follow_ups: bool = True


@router.patch("/messages/{message_id}")
def edit_message(message_id: int, body: MessagePatch, c: Reviewer) -> dict[str, Any]:
    m = c.get(OutreachMessage, message_id)
    if m.direction != "out" or m.status not in ("draft", "failed"):
        raise HTTPException(409, "Only a draft can be edited")
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(m, key, value.strip())
    c.db.commit()
    return message_out(m)


@router.post("/messages/{message_id}/approve")
def approve_message(message_id: int, body: ApproveIn, c: Reviewer) -> dict[str, Any]:
    m = c.get(OutreachMessage, message_id)
    try:
        sender.approve(c.ctx, c.db, c.workspace, m, c.user, body.follow_ups)
    except sender.OutreachError as exc:
        raise HTTPException(409, str(exc)) from exc
    c.audit("outreach.approve", "message", m.id, to=m.to_email, follow_ups=body.follow_ups)
    c.db.commit()
    return message_out(m)


@router.post("/messages/{message_id}/cancel")
def cancel_message(message_id: int, c: Reviewer) -> dict[str, Any]:
    m = c.get(OutreachMessage, message_id)
    if m.status != "queued":
        raise HTTPException(409, "This message is no longer waiting")
    m.status, m.error, m.approved_by, m.approved_at = "draft" if m.step == 0 else "cancelled", "", None, None
    if m.step == 0:
        sender.cancel_pending(c.db, m.creator_id, "The first email was cancelled")
    c.audit("outreach.cancel", "message", m.id)
    emit(c.db, c.ws, "outreach", {"creator_id": m.creator_id})
    c.db.commit()
    return message_out(m)


@router.delete("/messages/{message_id}", status_code=204)
def delete_message(message_id: int, c: Reviewer) -> None:
    m = c.get(OutreachMessage, message_id)
    if m.status not in ("draft", "cancelled"):
        raise HTTPException(409, "Only a draft can be deleted")
    creator = m.creator
    c.db.delete(m)
    c.db.flush()
    remaining = c.db.scalar(select(func.count(OutreachMessage.id)).filter_by(creator_id=creator.id))
    if not remaining and creator.stage == "drafted":
        set_stage(c.db, creator, "approved")
    c.db.commit()


# One creator -----------------------------------------------------------------------


class DraftIn(BaseModel):
    template_id: int | None = None


class StageIn(BaseModel):
    stage: Literal["approved", "drafted", "contacted", "replied", "booked", "declined"]


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=10_000)


class QuoteIn(BaseModel):
    price: float = Field(gt=0, le=10_000_000)
    currency: str = Field("", pattern=r"^([A-Z]{3})?$")
    format: Literal["shorts", "dedicated", "integration"] | None = None


def _approved(c: Viewer, creator_id: int) -> Creator:
    row = c.get(Creator, creator_id)
    if row.status != "approved":
        raise HTTPException(409, "Approve this creator first")
    return row


@router.get("/{creator_id}")
def thread(creator_id: int, c: Viewer) -> dict[str, Any]:
    row = c.get(Creator, creator_id)
    messages = c.db.scalars(
        select(OutreachMessage)
        .filter_by(creator_id=creator_id)
        .order_by(OutreachMessage.created_at, OutreachMessage.id)
    ).all()
    promo = c.db.scalar(select(PromoCampaign).filter_by(creator_id=creator_id).limit(1))
    quote = _quote(messages)
    values = variables(row, c.workspace, promo.tracking_code if promo else "")
    ai, names = c.ctx.llm(c.workspace), {p.id: p.name for p in PROVIDERS}
    return {
        "creator": decorate_contacts(c.db, c.ws, [creator_brief(row)])[0]
        | {"stage": row.stage or "approved", "timezone": zone_name(row.country)},
        "messages": [message_out(m) for m in messages],
        "opt_out": sender.OPT_OUT,
        "follow_up_days": [delay.days for _, delay in sender.FOLLOW_UP_AFTER],
        "fair": {f: fair_price(c.workspace, row, f).as_dict() for f in ("integration", "dedicated", "shorts")},
        "advice": advise(c.workspace, row, quote["price"], quote["currency"]) if quote else None,
        "blocked": bool(row.email and sender.do_not_contact(c.db, c.ws, row.email)),
        "promo_id": promo.id if promo else None,
        "stages": STAGES,
        "enabled": c.ctx.flag(c.workspace, "outreach_enabled"),
        "simulated": sender.simulating(c.ctx, c.workspace),
        "next_slot": iso(next_slot(utcnow(), row.country)),
        "variables": {name: value for name, value in values.items() if name != "subject"},
        "rewriter": names.get(c.ctx.store.active_ai(c.workspace), ai.name) if ai else "",
    }


class RewriteIn(BaseModel):
    creator_id: int
    subject: str = Field("", max_length=300)
    body: str = Field(min_length=1, max_length=10_000)
    tone: Literal["", "casual", "direct", "warm", "short"] = ""


@router.post("/rewrite")
def rewrite_draft(body: RewriteIn, c: Reviewer) -> dict[str, str]:
    """Another wording from the connected AI, to compare with. The draft itself is not changed."""
    c.get(Creator, body.creator_id)
    c.db.rollback()  # the AI takes a while, so hold no database state meanwhile
    try:
        pitch = rewrite(c.ctx, c.workspace, body.creator_id, body.subject, body.body, body.tone)
    except PitchError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"subject": pitch.subject, "body": pitch.body}


@router.post("/{creator_id}/draft", status_code=201)
def draft(creator_id: int, body: DraftIn, c: Reviewer) -> dict[str, Any]:
    c.get(Creator, creator_id)
    c.db.rollback()  # writing the pitch may call an AI, so hold no database state meanwhile
    try:
        message_id = create_draft(c.ctx, c.workspace, creator_id, body.template_id)
    except PitchError as exc:
        raise HTTPException(409, str(exc)) from exc
    c.audit("outreach.draft", "creator", creator_id)
    c.db.commit()
    return message_out(c.get(OutreachMessage, message_id))


@router.patch("/{creator_id}/stage")
def move(creator_id: int, body: StageIn, c: Reviewer) -> dict[str, str]:
    row = _approved(c, creator_id)
    before = row.stage
    try:
        promo = c.db.scalar(select(PromoCampaign.id).filter_by(creator_id=creator_id).limit(1))
        if body.stage == "booked" and not promo and row.platform != CONTACT_PLATFORM:  # only creators make videos
            book(c.db, c.workspace, row)
        else:
            set_stage(c.db, row, body.stage)
    except StageError as exc:
        raise HTTPException(409, str(exc)) from exc
    if body.stage in ("declined", "booked", "replied"):
        sender.cancel_pending(c.db, creator_id, f"Moved to {body.stage}")
    c.audit("outreach.stage", "creator", creator_id, title=row.title, stage=body.stage, was={"stage": before})
    emit(c.db, c.ws, "outreach", {"creator_id": creator_id})
    c.db.commit()
    return {"stage": body.stage}


@router.post("/{creator_id}/replies", status_code=201)
def paste_reply(creator_id: int, body: TextIn, c: Reviewer) -> dict[str, Any]:
    _approved(c, creator_id)
    c.db.rollback()
    message_id = inbox.log_reply(c.ctx, c.workspace, creator_id, body.text.strip())
    return message_out(c.get(OutreachMessage, message_id))


@router.post("/{creator_id}/messages", status_code=201)
def write_reply(creator_id: int, body: TextIn, c: Reviewer) -> dict[str, Any]:
    """A draft answer in the same conversation. It is sent only after it is approved."""
    row = _approved(c, creator_id)
    last = c.db.scalar(
        select(OutreachMessage).filter_by(creator_id=creator_id).order_by(OutreachMessage.id.desc()).limit(1)
    )
    subject = (last.subject if last else "") or c.workspace.product_name or c.workspace.name
    steps = c.db.scalar(select(func.max(OutreachMessage.step)).filter_by(creator_id=creator_id)) or 0
    m = OutreachMessage(
        workspace_id=c.ws,
        creator_id=creator_id,
        step=max(sender.REPLY_STEP, steps + 1),
        to_email=row.email,
        subject=subject if subject.lower().startswith("re:") else f"Re: {subject}"[:300],
        body=body.text.strip(),
        status="draft",
    )
    c.db.add(m)
    emit(c.db, c.ws, "outreach", {"creator_id": creator_id})
    c.db.commit()
    return message_out(m)


@router.post("/{creator_id}/negotiate")
def negotiate(creator_id: int, body: QuoteIn, c: Viewer) -> dict[str, Any]:
    return advise(c.workspace, c.get(Creator, creator_id), body.price, body.currency, body.format)


@router.post("/{creator_id}/rate-card")
def read_rate_card(creator_id: int, body: TextIn, c: Viewer) -> list[dict[str, Any]]:
    rows = rate_card(c.workspace, c.get(Creator, creator_id), body.text)
    if not rows:
        raise HTTPException(422, "No prices found. Include a currency, like $300.")
    return rows
