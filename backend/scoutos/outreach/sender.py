"""Queue and send approved pitches, slowly, at reasonable hours, and never twice to the same person."""

from __future__ import annotations

import logging
import random
import re
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.activity import record
from ..core.clock import day_start_utc, utcnow
from ..core.events import emit
from ..db.models import (
    Creator,
    DNCEntry,
    OutreachMessage,
    PitchTemplate,
    PromoCampaign,
    SystemState,
    User,
    Workspace,
)
from . import mailers
from .pitch import render, tracking_code, unfilled, variables
from .stages import advance
from .windows import next_slot

log = logging.getLogger(__name__)
FOLLOW_UP_AFTER = (("followup_1", timedelta(days=3)), ("followup_2", timedelta(days=8)))
REPLY_STEP = 10  # steps from here on are replies in a conversation, not pitches
OPT_OUT = "If you'd rather not hear from me, reply STOP and I won't write again."
DAILY_CAP = 30
MAX_ATTEMPTS = 3
ADDRESS = re.compile(r"[^@\s<>,;\"]+@[^@\s<>,;\"]+\.[^@\s<>,;\"]{2,}")


class OutreachError(ValueError):
    """Safe to show."""


def simulating(ctx: AppContext, workspace: Workspace) -> bool:
    return ctx.settings.dry_run or workspace.is_demo


def do_not_contact(s: Session, workspace_id: int, address: str) -> DNCEntry | None:
    address = address.strip().lower()
    return s.scalar(
        select(DNCEntry)
        .where(DNCEntry.workspace_id == workspace_id, DNCEntry.value.in_((address, "@" + address.rsplit("@", 1)[-1])))
        .limit(1)
    )


def block(s: Session, workspace_id: int, address: str, reason: str) -> None:
    address = address.strip().lower()
    if not s.scalar(select(DNCEntry.id).filter_by(workspace_id=workspace_id, value=address)):
        s.add(DNCEntry(workspace_id=workspace_id, value=address, reason=reason[:200]))
        s.flush()


def cancel_pending(s: Session, creator_id: int, reason: str) -> int:
    return s.execute(
        update(OutreachMessage)
        .where(
            OutreachMessage.creator_id == creator_id,
            OutreachMessage.direction == "out",
            OutreachMessage.status == "queued",
        )
        .values(status="cancelled", error=reason)
    ).rowcount


def _already_pitched(s: Session, message: OutreachMessage, live: bool) -> Creator | None:
    """Another profile in this workspace that shares the address or is the same person."""
    creator = message.creator
    same = [OutreachMessage.to_email == message.to_email]
    if creator.person_key:
        same.append(Creator.person_key == creator.person_key)
    done = ("queued", "sending", "sent") if live else ("queued", "sending", "sent", "simulated")
    return s.scalar(
        select(Creator)
        .join(OutreachMessage, OutreachMessage.creator_id == Creator.id)
        .where(
            Creator.workspace_id == creator.workspace_id,
            Creator.id != creator.id,
            OutreachMessage.direction == "out",
            OutreachMessage.status.in_(done),
            or_(*same),
        )
        .limit(1)
    )


def approve(ctx: AppContext, s: Session, workspace: Workspace, message: OutreachMessage, user: User, follow_ups: bool):
    """A person signs off this exact text. It then waits for its turn; nothing is sent here."""
    simulate, creator = simulating(ctx, workspace), message.creator
    if not ctx.flag(workspace, "outreach_enabled"):
        raise OutreachError("Email outreach is off. Turn it on in Settings, under Features.")
    if message.direction != "out" or message.status not in ("draft", "failed"):
        raise OutreachError("Only a draft can be approved")
    if creator.status != "approved" or creator.stage == "declined":
        raise OutreachError("This creator is no longer in outreach")
    message.to_email = message.to_email.strip().lower()
    if not ADDRESS.fullmatch(message.to_email):
        raise OutreachError("Add a valid email address first")
    if not message.subject.strip() or not message.body.strip():
        raise OutreachError("Write a subject and a message first")
    code = s.scalar(select(PromoCampaign.tracking_code).filter_by(creator_id=creator.id).limit(1)) or ""
    if missing := unfilled(variables(creator, workspace, code), message.subject, message.body):
        raise OutreachError(f"Fill in {{{{{missing[0]}}}}} first")
    message.subject = render(message.subject, creator, workspace, code)[:300]  # the exact text the preview showed
    message.body = render(message.body, creator, workspace, code)
    if do_not_contact(s, workspace.id, message.to_email):
        raise OutreachError("This address is on the do-not-contact list")
    is_reply = message.step >= REPLY_STEP
    if not is_reply and (other := _already_pitched(s, message, not simulate)):
        raise OutreachError(f"{other.title} uses the same contact and already has a pitch")
    if not simulate and not ctx.store.active_email(s, workspace):
        raise OutreachError("Connect an email account in Integrations first")
    now = utcnow()
    if message.step == 0:
        cancel_pending(s, creator.id, "Replaced by a newer pitch")  # follow-ups of a failed first try
    message.status, message.error, message.attempts = "queued", "", 0
    message.approved_by, message.approved_at, message.dry_run = user.id, now, simulate
    message.scheduled_at = now if is_reply else next_slot(now, creator.country)
    if follow_ups and message.step == 0:
        for step, (kind, delay) in enumerate(FOLLOW_UP_AFTER, 1):
            template = s.scalar(
                select(PitchTemplate).filter_by(workspace_id=workspace.id, kind=kind, active=True).limit(1)
            )
            if template:
                code = tracking_code(creator)
                s.add(
                    OutreachMessage(
                        workspace_id=workspace.id,
                        creator_id=creator.id,
                        template_id=template.id,
                        step=step,
                        to_email=message.to_email,
                        subject=render(template.subject, creator, workspace, code, message.subject)[:300],
                        body=render(template.body, creator, workspace, code),
                        status="queued",
                        approved_by=user.id,
                        approved_at=now,
                        dry_run=simulate,
                        scheduled_at=next_slot(message.scheduled_at + delay, creator.country),
                    )
                )
    s.flush()
    emit(s, workspace.id, "outreach", {"creator_id": creator.id})


def _state(s: Session, workspace_id: int) -> SystemState:
    key = f"outreach:{workspace_id}"
    return s.get(SystemState, key) or s.merge(SystemState(key=key, value={}))


def _first_email(s: Session, creator_id: int) -> OutreachMessage | None:
    return s.scalar(
        select(OutreachMessage)
        .filter_by(creator_id=creator_id, direction="out", step=0)
        .order_by(OutreachMessage.id.desc())
        .limit(1)
    )


def _stop_reason(s: Session, m: OutreachMessage, creator: Creator, simulate: bool) -> str:
    if creator.status != "approved" or creator.stage in ("declined", "booked") and m.step < REPLY_STEP:
        return "The creator left outreach"
    if do_not_contact(s, m.workspace_id, m.to_email):
        return "The address is on the do-not-contact list"
    if 0 < m.step < REPLY_STEP:
        if s.scalar(
            select(OutreachMessage.id)
            .where(
                OutreachMessage.creator_id == creator.id,
                OutreachMessage.direction == "in",
                OutreachMessage.classification != "AUTO_REPLY",
            )
            .limit(1)
        ):
            return "The creator replied"
        first = _first_email(s, creator.id)
        if not first or first.status not in (("simulated", "sent") if simulate else ("sent",)):
            return "The first email was not sent"
    return ""


def _claim(ctx: AppContext, workspace_id: int, now: datetime) -> tuple[Workspace, int, bool] | None:
    """Take the next due message, marked `sending` before any network call so it can never go out twice."""
    with ctx.db.session() as s:
        workspace = s.get_one(Workspace, workspace_id)
        simulate = simulating(ctx, workspace)
        state = _state(s, workspace_id)
        if (after := state.value.get("next_at")) and now < datetime.fromisoformat(after):
            return None
        cap = int(workspace.settings.get("outreach_daily_cap", DAILY_CAP))
        today = s.scalar(
            select(func.count()).where(
                OutreachMessage.workspace_id == workspace_id,
                OutreachMessage.direction == "out",
                OutreachMessage.sent_at >= day_start_utc(now),
            )
        )
        if today >= cap:
            return None
        due = s.scalars(
            select(OutreachMessage)
            .where(
                OutreachMessage.workspace_id == workspace_id,
                OutreachMessage.status == "queued",
                OutreachMessage.scheduled_at <= now,
            )
            .order_by((OutreachMessage.step >= REPLY_STEP).desc(), OutreachMessage.scheduled_at)
        )
        for m in due:
            creator = m.creator
            if 0 < m.step < REPLY_STEP and (first := _first_email(s, creator.id)) and first.status == "queued":
                m.scheduled_at = now + timedelta(days=1)  # the daily cap is holding the first email back
                continue
            if reason := _stop_reason(s, m, creator, simulate):
                m.status, m.error = "cancelled", reason
                continue
            if m.dry_run and not simulate:
                # Approved while nothing could leave the server, so it needs a fresh decision.
                m.status, m.error = "draft", "Approved during a dry run. Approve it again to send it."
                continue
            slot = now if m.step >= REPLY_STEP else next_slot(now, creator.country)
            if slot > now:
                m.scheduled_at = slot
                continue
            m.status = "sending"
            m.attempts += 1
            return workspace, m.id, simulate
    return None


def send_due(ctx: AppContext, workspace_id: int, now: datetime | None = None, rng: random.Random | None = None) -> bool:
    """Send at most one message, then wait 3 to 12 minutes before the next. True if one was handled."""
    now, rng = now or utcnow(), rng or random.Random()
    claimed = _claim(ctx, workspace_id, now)
    if not claimed:
        return False
    workspace, message_id, simulate = claimed
    with ctx.db.session() as s:
        m = s.get_one(OutreachMessage, message_id)
        provider = "" if simulate else ctx.store.active_email(s, workspace) or ""
        credentials = ctx.store.credentials(s, workspace_id, provider) if provider else None
        sent = s.scalars(
            select(OutreachMessage)
            .where(OutreachMessage.creator_id == m.creator_id, OutreachMessage.provider_message_id.is_not(None))
            .order_by(OutreachMessage.id)
        ).all()
        from_email = mailers.sender_address(provider, credentials) if credentials else ""
        body = m.body if m.step >= REPLY_STEP else f"{m.body.rstrip()}\n\n{OPT_OUT}"
        name = (credentials or {}).get("from_name") or workspace.sender_name
        thread = next((x.thread_ref for x in reversed(sent) if x.thread_ref and x.provider == provider), "")
        out = mailers.Outgoing(
            m.to_email, m.subject, body, from_email, name, thread, [x.provider_message_id for x in sent]
        )
    result, problem = None, None
    if not simulate:
        try:
            if not credentials or not from_email:
                raise mailers.MailError("Connect an email account in Integrations first", permanent=True)
            result = mailers.send(ctx, workspace_id, provider, credentials, out)
        except mailers.MailError as exc:
            problem = exc
    with ctx.db.session() as s:
        m = s.get_one(OutreachMessage, message_id)
        creator = m.creator
        _state(s, workspace_id).value = {"next_at": (now + timedelta(minutes=rng.uniform(3, 12))).isoformat()}
        if problem:
            retry = not problem.permanent and m.attempts < MAX_ATTEMPTS
            m.status, m.error = "queued" if retry else "failed", str(problem)
            m.scheduled_at = now + timedelta(minutes=15 * m.attempts)
            if not retry:
                record(s, workspace_id, "outreach", f"Could not email {creator.title}. {problem}", "error")
        else:
            m.status = "simulated" if simulate else "sent"
            m.dry_run, m.sent_at, m.error = simulate, now, ""
            if result:
                m.provider, m.from_email = provider, from_email
                m.provider_message_id, m.thread_ref = result.message_id, result.thread_ref
                template = s.get(PitchTemplate, m.template_id) if m.template_id and m.step == 0 else None
                if template:
                    template.sends += 1
            verb = "Dry run: would have emailed" if simulate else "Emailed"
            record(s, workspace_id, "outreach", f"{verb} {creator.title}", "success", creator_id=creator.id)
            if m.step < REPLY_STEP:
                advance(s, creator, "contacted")
            if m.step == 0:  # count follow-ups from the real send, which can be days after approval
                for f in s.scalars(
                    select(OutreachMessage).filter_by(creator_id=creator.id, direction="out", status="queued")
                ):
                    if 0 < f.step <= len(FOLLOW_UP_AFTER):
                        f.scheduled_at = next_slot(now + FOLLOW_UP_AFTER[f.step - 1][1], creator.country)
        emit(s, workspace_id, "outreach", {"creator_id": creator.id})
    return True


def recover(ctx: AppContext) -> None:
    """A message left in `sending` may or may not have gone out, so a person decides."""
    with ctx.db.session() as s:
        s.execute(
            update(OutreachMessage)
            .where(OutreachMessage.status == "sending")
            .values(
                status="failed", error="ScoutOS stopped while sending this. Check your Sent folder before retrying."
            )
        )
