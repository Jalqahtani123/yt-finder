"""Read replies to our own emails, sort them, and stop follow-ups."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import Creator, OutreachMessage, PitchTemplate, SystemState, Workspace
from . import mailers
from .classify import POSITIVE, Reply, classify, is_opt_out
from .sender import block, cancel_pending
from .stages import advance, set_stage

log = logging.getLogger(__name__)
LOOK_BACK = timedelta(days=60)
_BOUNCE = re.compile(r"^(mailer-daemon|postmaster)@", re.I)
WORDS = {
    "INTERESTED": "is interested",
    "SENT_PRICE": "sent a price",
    "NEEDS_INFO": "has a question",
    "DECLINED": "declined",
    "AUTO_REPLY": "sent an automatic reply",
}


def apply_reply(s: Session, creator: Creator, message: OutreachMessage, reply: Reply) -> None:
    """Update the pipeline from a sorted reply. `message` is already stored."""
    message.classification, message.classification_confidence = reply.label, reply.confidence
    message.quoted_price, message.quoted_currency = reply.quoted_price, reply.quoted_currency
    ws = creator.workspace_id
    record(s, ws, "reply", f"{creator.title} {WORDS[reply.label]}", "info", creator_id=creator.id)
    if reply.label == "AUTO_REPLY":
        return
    cancel_pending(s, creator.id, "The creator replied")
    earlier = s.scalars(
        select(OutreachMessage.classification).where(
            OutreachMessage.creator_id == creator.id,
            OutreachMessage.direction == "in",
            OutreachMessage.id != message.id,
            OutreachMessage.classification != "AUTO_REPLY",
        )
    ).all()
    first = s.scalar(select(OutreachMessage).filter_by(creator_id=creator.id, step=0, direction="out", status="sent"))
    template = s.get(PitchTemplate, first.template_id) if first and first.template_id else None
    if template:
        template.replies += not earlier
        template.positives += reply.label in POSITIVE and not any(e in POSITIVE for e in earlier)
    if is_opt_out(message.body):
        address = message.from_email or creator.email
        if address:
            block(s, ws, address, "Asked not to be contacted")
    if creator.status == "approved":
        if reply.label == "DECLINED" and creator.stage != "booked":
            set_stage(s, creator, "declined")
        else:
            advance(s, creator, "replied")
    price = f" It quotes {reply.quoted_price:,.0f} {reply.quoted_currency}." if reply.quoted_price else ""
    data = {
        "title": f"{creator.title} {WORDS[reply.label]}",
        "body": f"{message.body[:300]}{price}",
        "path": f"/outreach?creator={creator.id}",
    }
    emit(s, ws, "outreach.reply", data)
    emit(s, ws, "outreach", {"creator_id": creator.id})


def log_reply(ctx: AppContext, workspace: Workspace, creator_id: int, text: str) -> int:
    """A reply that arrived somewhere else, pasted in by a person."""
    with ctx.db.session() as s:
        pitch = s.scalar(select(OutreachMessage.body).filter_by(creator_id=creator_id, direction="out", step=0)) or ""
    reply = classify(ctx.llm(workspace), text, pitch)
    with ctx.db.session() as s:
        creator = s.get_one(Creator, creator_id)
        message = OutreachMessage(
            workspace_id=workspace.id,
            creator_id=creator_id,
            direction="in",
            from_email=creator.email,
            body=text,
            status="received",
        )
        s.add(message)
        s.flush()
        apply_reply(s, creator, message, reply)
        return message.id


def _bounced(ctx: AppContext, workspace_id: int, original_id: int) -> None:
    with ctx.db.session() as s:
        m = s.get_one(OutreachMessage, original_id)
        if m.status == "failed":
            return
        m.status, m.error = "failed", "The address does not accept mail"
        cancel_pending(s, m.creator_id, "The first email bounced")
        block(s, workspace_id, m.to_email, "Bounced")
        record(s, workspace_id, "outreach", f"Email to {m.creator.title} bounced", "warning", creator_id=m.creator_id)
        emit(s, workspace_id, "outreach", {"creator_id": m.creator_id})


def poll(ctx: AppContext, workspace: Workspace, now: datetime | None = None) -> int:
    """Fetch new replies. Reads only messages that belong to conversations ScoutOS started."""
    now, key = now or utcnow(), f"inbox:{workspace.id}"
    with ctx.db.session() as s:
        ours = s.scalars(
            select(OutreachMessage).where(
                OutreachMessage.workspace_id == workspace.id,
                OutreachMessage.status == "sent",
                OutreachMessage.sent_at >= now - LOOK_BACK,
            )
        ).all()
        provider = ctx.store.active_email(s, workspace) if ours else None
        credentials = ctx.store.credentials(s, workspace.id, provider) if provider else None
        if not credentials:
            return 0
        state = s.get(SystemState, key)
        seen = datetime.fromisoformat(state.value["since"]) if state else min(m.sent_at for m in ours)
        known = set(
            s.scalars(select(OutreachMessage.provider_message_id).filter_by(workspace_id=workspace.id, direction="in"))
        )
    by_id = {m.provider_message_id: m for m in ours if m.provider_message_id}
    by_thread = {m.thread_ref: m for m in ours if m.thread_ref}
    by_address = {m.to_email: m for m in ours}

    def original(i: mailers.Incoming) -> OutreachMessage | None:
        found = next((by_id[r] for r in i.references if r in by_id), None) or by_thread.get(i.thread_ref)
        return found or by_address.get(i.from_email)

    def relevant(i: mailers.Incoming) -> bool:
        return i.message_id not in known and original(i) is not None

    threads = [m.thread_ref for m in ours if m.provider == provider]
    # An hour of overlap covers slow delivery; message IDs keep repeats out.
    incoming = mailers.fetch(ctx, workspace.id, provider, credentials, seen - timedelta(hours=1), threads, relevant)
    count = 0
    for item in sorted(incoming, key=lambda i: i.received_at):
        source = original(item)
        if not source or item.message_id in known:
            continue
        known.add(item.message_id)
        if _BOUNCE.match(item.from_email):
            _bounced(ctx, workspace.id, source.id)
            continue
        reply = classify(ctx.llm(workspace), item.body, source.body, item.automatic)
        with ctx.db.session() as s:
            creator = s.get_one(Creator, source.creator_id)
            message = OutreachMessage(
                workspace_id=workspace.id,
                creator_id=creator.id,
                template_id=source.template_id,
                direction="in",
                from_email=item.from_email,
                subject=item.subject,
                body=item.body,
                status="received",
                provider=provider,
                provider_message_id=item.message_id or None,
                thread_ref=item.thread_ref or source.thread_ref,
                created_at=min(item.received_at, now),
            )
            s.add(message)
            s.flush()
            apply_reply(s, creator, message, reply)
        count += 1
    with ctx.db.session() as s:
        s.merge(SystemState(key=key, value={"since": now.isoformat()}))
    return count
