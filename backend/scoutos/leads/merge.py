"""Make one lead of two. Everything either of them had ends up on the one that stays, in one transaction."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from ..core.events import emit
from ..core.undo import fields
from ..db.models import (
    ActivityLog,
    AIFeedbackRule,
    BrowserSession,
    Creator,
    CreatorLink,
    CreatorVideo,
    Entity,
    EntityFeedback,
    EntityTag,
    FeedbackEvent,
    FraudEntry,
    LeadNote,
    OutreachMessage,
    PromoCampaign,
    Workspace,
)
from ..discovery import fraud
from ..entities import review
from ..learning import feedback
from ..outreach.stages import STAGES
from .duplicates import Kind, forget

# What is decided together. A handle from one platform with the link of another would describe nobody.
SETTLED = ("status", "filtered_reason", "filtered_rule_id", "reviewed_at", "reviewed_by", "snoozed_until")
CREATOR: dict[str, tuple[str, ...]] = {
    "title": ("title", "description"),
    "source": ("platform", "platform_id", "handle", "url", "avatar_url", "avatar_hash"),
    "email": ("email",),
    "discord": ("discord",),
    "instagram": ("instagram",),
    "twitter": ("twitter",),
    "country": ("country", "declared_language", "spoken_language", "spoken_confidence", "speech"),
    "metrics": ("subscribers", "total_views", "video_count", "avg_views", "avg_likes", "avg_comments",
                "engagement_rate", "view_sub_ratio", "shorts_ratio", "uploads_per_week", "last_upload_at",
                "integrity_badge", "integrity_score", "integrity_notes", "brand_safety"),
    "score": ("ai_score", "promo_score", "committee", "pitch_hook", "recommended_format", "cpm_low", "cpm_high"),
    "status": (*SETTLED, "stage"),
}  # fmt: skip
ENTITY: dict[str, tuple[str, ...]] = {
    "title": ("title", "subtitle"),
    "source": ("source_plugin", "external_id", "url", "fingerprint", "run_id"),
    "place": ("city", "country", "lat", "lng"),
    "email": (), "phone": (), "discord": (), "details": (),
    "score": ("ai_score", "ai_reason", "scored_by", "score_parts"),
    "status": SETTLED,
}  # fmt: skip
CONTACTS = ("email", "phone", "discord")
MARK = {"title": "title", "source": "url", "country": "country", "metrics": "subscribers", "score": "ai_score"}  # fmt: skip
STANDING = ("pending", "filtered", "skipped", "rejected", "approved", "banned")


class MergeError(ValueError):
    """Why two leads cannot become one. The message is safe to show."""


def choices(kind: Kind) -> tuple[str, ...]:
    return tuple(CREATOR if kind == "creator" else ENTITY)


def _contact(s: Session, lead: Creator | Entity) -> Creator | None:
    """The row outreach is written to: the creator itself, or the contact that stands for an entity."""
    if isinstance(lead, Creator):
        return lead
    return s.get(Creator, lead.contact_id) if lead.contact_id else None


def _progress(s: Session, lead: Creator | Entity) -> tuple[int, int]:
    """How far outreach has got, which no merge may forget, and then the decision."""
    contact = _contact(s, lead)
    stage = contact.stage if contact and lead.status == "approved" else ""
    return STAGES.index(stage) if stage in STAGES else -1, STANDING.index(lead.status)


def _history(s: Session, lead: Creator | Entity) -> int:
    contact = _contact(s, lead)
    if not contact:
        return 0
    return sum(s.scalar(select(func.count()).where(t.creator_id == contact.id)) or 0 for t in (OutreachMessage, PromoCampaign))  # fmt: skip


def suggest(s: Session, a: Creator | Entity, b: Creator | Entity) -> dict[str, int]:
    """Whose value to keep for each group: one that is filled in, otherwise the newer one, and the further decision.
    `keep` is the row that stays: the one more has happened to, otherwise the older one."""
    old, new = sorted((a, b), key=lambda lead: lead.id)
    keep = max((old, new), key=lambda lead: (_progress(s, lead)[0], _history(s, lead), _progress(s, lead)[1], -lead.id))
    picks = {"keep": keep.id}
    for name in choices("creator" if isinstance(a, Creator) else "entity"):
        if name == "status":
            picks[name] = max((old, new), key=lambda lead: (*_progress(s, lead), -lead.id)).id
            continue
        filled = [lead for lead in (old, new) if _value(lead, name)]
        fresh = name in ("metrics", "score", "details")
        picks[name] = (filled[0] if len(filled) == 1 else new if fresh else keep).id
    return picks


def _value(lead: Creator | Entity, name: str) -> Any:
    if isinstance(lead, Entity):
        if name in CONTACTS:
            return (lead.contacts_json or {}).get(name)
        if name == "details":
            return lead.attributes_json
        if name == "place":
            return lead.lat is not None or lead.city
    return getattr(lead, MARK.get(name, name))


def _values(a: Creator | Entity, b: Creator | Entity, picks: dict[str, int]) -> dict[str, Any]:
    """Every column of the lead that stays. What the chosen side does not know is taken from the other one."""
    kept, gone = (a, b) if picks["keep"] == a.id else (b, a)
    groups, values = CREATOR if isinstance(a, Creator) else ENTITY, {}
    for name, names in groups.items():
        best, rest = (a, b) if picks[name] == a.id else (b, a)
        values |= {column: getattr(best, column) for column in names}
        if name in ("title", "country", "place"):
            values |= {c: getattr(rest, c) for c in names if c not in ("lat", "lng") and not values[c]}
        if name == "place" and values["lat"] is None:
            values |= {"lat": rest.lat, "lng": rest.lng}
    if isinstance(a, Creator):
        values |= {"emails": _union([values["email"]], kept.emails, gone.emails, [kept.email, gone.email]),
                   "links": _union(kept.links, gone.links), "person_key": kept.person_key or gone.person_key}  # fmt: skip
        return values | {c: getattr(kept, c) or getattr(gone, c) for c in ("query_id", "campaign_id", "competitor_id")}
    sides = {a.id: a, b.id: b}
    contacts = dict(gone.contacts_json or {}) | {k: v for k, v in (kept.contacts_json or {}).items() if v}
    for name in CONTACTS:
        contacts[name] = (sides[picks[name]].contacts_json or {}).get(name) or contacts.get(name, "")
    best, rest = (a, b) if picks["details"] == a.id else (b, a)
    return values | {"contacts_json": contacts, "attributes_json": {**(rest.attributes_json or {}), **(best.attributes_json or {})}}  # fmt: skip


def _union(*lists: list[Any] | None) -> list[Any]:
    return list(dict.fromkeys(value for values in lists for value in values or [] if value))


def _move(s: Session, column: Any, gone: int, kept: int) -> int:
    return s.execute(update(column.class_).where(column == gone).values({column.key: kept})).rowcount


def _move_unless(s: Session, column: Any, same: tuple[Any, ...], gone: int, kept: int) -> int:
    """Move the rows the other side does not have already, as both may hold the same video or tag."""
    table, moved = column.class_, 0
    have = {tuple(row) for row in s.execute(select(*same).where(column == kept))}
    for row_id, *key in s.execute(select(table.id, *same).where(column == gone)).all():
        if tuple(key) in have:
            s.execute(delete(table).where(table.id == row_id))
        else:
            s.execute(update(table).where(table.id == row_id).values({column.key: kept}))
            moved += 1
    return moved


def _conversation(s: Session, gone: Creator, kept: Creator) -> dict[str, int]:
    """Messages and bookings. If both were written to, what still waited on the other side is not sent."""
    out = OutreachMessage
    begun = s.scalar(select(out.id).where(out.creator_id == kept.id, out.direction == "out", out.status != "cancelled").limit(1))  # fmt: skip
    if begun:
        waiting = (out.creator_id == gone.id, out.direction == "out", out.status.in_(("draft", "failed", "queued")))
        s.execute(update(out).where(*waiting).values(status="cancelled", error="Merged with another conversation"))
    return {"messages": _move(s, out.creator_id, gone.id, kept.id),
            "promos": _move(s, PromoCampaign.creator_id, gone.id, kept.id)}  # fmt: skip


def _creator_rows(s: Session, gone: Creator, kept: Creator) -> dict[str, int]:
    moved = _conversation(s, gone, kept)
    moved["videos"] = _move_unless(s, CreatorVideo.creator_id, (CreatorVideo.video_id,), gone.id, kept.id)
    _move_unless(s, CreatorLink.source_id, (CreatorLink.target_ref, CreatorLink.kind), gone.id, kept.id)
    _move(s, CreatorLink.target_id, gone.id, kept.id)
    s.execute(delete(CreatorLink).where(CreatorLink.source_id == CreatorLink.target_id))
    moved["decisions"] = _move(s, FeedbackEvent.creator_id, gone.id, kept.id)
    _move(s, AIFeedbackRule.creator_id, gone.id, kept.id)
    _move(s, FraudEntry.creator_id, gone.id, kept.id)
    _move(s, Entity.contact_id, gone.id, kept.id)
    moved["checks"] = _move(s, BrowserSession.creator_id, gone.id, kept.id)
    moved["notes"] = _move(s, LeadNote.creator_id, gone.id, kept.id)
    _move_unless(s, EntityTag.creator_id, (EntityTag.tag_id,), gone.id, kept.id)
    _activity(s, kept.workspace_id, "$.creator_id", gone.id, kept.id)
    return moved


def _activity(s: Session, workspace_id: int, key: str, gone: int, kept: int) -> None:
    data = ActivityLog.data
    mine = (ActivityLog.workspace_id == workspace_id, func.json_extract(data, key) == gone)
    s.execute(update(ActivityLog).where(*mine).values(data=func.json_set(data, key, kept)))


def _entity_rows(s: Session, gone: Entity, kept: Entity) -> dict[str, int]:
    moved = {"decisions": _move(s, EntityFeedback.entity_id, gone.id, kept.id)}
    _move(s, AIFeedbackRule.entity_id, gone.id, kept.id)
    _move(s, FraudEntry.entity_id, gone.id, kept.id)
    moved["checks"] = _move(s, BrowserSession.entity_id, gone.id, kept.id)
    moved["notes"] = _move(s, LeadNote.entity_id, gone.id, kept.id)
    _move_unless(s, EntityTag.entity_id, (EntityTag.tag_id,), gone.id, kept.id)
    _activity(s, kept.workspace_id, "$.entity_id", gone.id, kept.id)
    theirs, ours = _contact(s, gone), _contact(s, kept)
    if theirs and ours:
        for name in ("email", "discord", "instagram", "twitter", "url"):
            setattr(ours, name, getattr(ours, name) or getattr(theirs, name))
        if STAGES.index(theirs.stage or "approved") > STAGES.index(ours.stage or "approved"):
            ours.stage = theirs.stage
        moved |= _creator_rows(s, theirs, ours) | {k: moved[k] for k in ("decisions", "checks", "notes")}
        gone.contact_id = None
        s.flush()
        s.execute(delete(Creator).where(Creator.id == theirs.id))
        s.expunge(theirs)
    elif theirs:
        kept.contact_id, gone.contact_id = theirs.id, None
        s.flush()
        theirs.platform_id = str(kept.id)
        moved |= {"messages": _history(s, kept)}
    return moved


def _one_decision(s: Session, loser: Creator | Entity) -> None:
    """One lead has one decision. The other one is taken back, with what it had taught and blocked."""
    if isinstance(loser, Creator):
        if event := feedback.latest_event(s, loser.id):
            feedback._revert(s, event)
        if loser.status == "banned":
            fraud.release(s, loser.id)
    elif standing := review._latest(s, loser.id):
        review._revert(s, loser, standing)


def merge(s: Session, workspace: Workspace, kind: Kind, a_id: int, b_id: int, wanted: dict[str, int]) -> dict[str, Any]:
    """Returns the lead that stays, and what was moved to it. Commit afterwards."""
    s.rollback()
    s.execute(text("BEGIN IMMEDIATE"))  # nobody writes to either of them meanwhile
    table: Callable[..., Any] = Creator if kind == "creator" else Entity  # type: ignore[assignment]
    pair = [s.get(table, i) for i in (a_id, b_id)]  # type: ignore[arg-type]
    if a_id == b_id or any(not lead or lead.workspace_id != workspace.id for lead in pair):
        raise LookupError
    a, b = pair
    if kind == "entity" and a.entity_type != b.entity_type:
        raise MergeError("These are two different kinds of leads")
    picks = suggest(s, a, b)
    written = any(_progress(s, lead)[0] >= STAGES.index("contacted") for lead in pair)
    for name, side in wanted.items():
        if name in picks and name != "keep" and side in (a_id, b_id) and not (name == "status" and written):
            picks[name] = side  # once somebody was written to, that is a fact and no longer a choice
    kept, gone = (a, b) if picks["keep"] == a_id else (b, a)
    values = _values(a, b, picks)
    _one_decision(s, b if picks["status"] == a_id else a)
    before = {k: v for k, v in fields(gone).items() if isinstance(v, str | int | float) and len(str(v)) <= 200}
    gone_id, title = gone.id, gone.title
    s.flush()
    moved = (_creator_rows if kind == "creator" else _entity_rows)(s, gone, kept)
    forget(s, workspace.id, kind, gone_id, kept.id)
    s.flush()
    s.expunge(gone)
    s.execute(delete(table).where(table.id == gone_id))  # type: ignore[attr-defined]
    s.expire(kept)
    for name, value in values.items():
        setattr(kept, name, value)
    s.flush()
    ref = {"creator_id": kept.id} if kind == "creator" else {"ref": f"entity:{kept.id}"}
    emit(s, workspace.id, "creator.updated" if kind == "creator" else "entity.updated", ref)
    return {"lead": kept, "gone": gone_id, "title": title, "moved": moved, "before": before,
            "picks": {k: v for k, v in picks.items() if k != "keep"}}  # fmt: skip
