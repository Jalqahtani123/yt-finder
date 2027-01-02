"""Everything that happened to one lead, put together from what the other tables already keep. Nothing is made up here.

Each event has a `type` and the values that go with it. The page writes the sentence.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import iso
from ..db.models import (
    AuditLog,
    BrowserSession,
    Competitor,
    Creator,
    Entity,
    EntityFeedback,
    FeedbackEvent,
    LeadNote,
    OutreachMessage,
    PromoCampaign,
    PromoSnapshot,
    User,
)
from .tags import find_tag

Event = dict[str, Any]
KINDS = ("decisions", "browser", "outreach", "notes", "checks")
# Kept in the audit log only. Decisions and messages have tables of their own.
AUDITED = {
    "creator.undo": ("decisions", "undone"),
    "entity.undo": ("decisions", "undone"),
    "outreach.stage": ("outreach", "stage"),
    "lead.snooze": ("decisions", "snoozed"),
    "lead.wake": ("decisions", "woken"),
    "lead.tag": ("decisions", "tagged"),
    "lead.untag": ("decisions", "untagged"),
    "duplicate_merged": ("decisions", "merged"),
}


class _Timeline:
    def __init__(self, s: Session, lead: Creator | Entity) -> None:
        self.s, self.lead, self.events = s, lead, []
        self.creator = lead if isinstance(lead, Creator) else None
        self.names = dict(s.execute(select(User.id, User.username)).all())

    def add(self, at: datetime | None, key: str, kind: str, type: str, actor: str = "", detail: str = "", **values: Any) -> None:  # fmt: skip
        if at:
            self.events.append({"id": key, "at": iso(at), "kind": kind, "type": type, "actor": actor, "detail": detail,
                                "values": values})  # fmt: skip

    def found(self) -> None:
        lead = self.lead
        if self.creator:
            rival = self.s.get(Competitor, lead.competitor_id) if lead.competitor_id else None
            source = {"query": lead.query.text if lead.query else "", "source": lead.source_type, "rival": rival.name if rival else ""}  # fmt: skip
            at, by = lead.found_at, (lead.committee or {}).get("model") or "rules"
        else:
            source, at, by = (
                {"query": "", "source": lead.source_plugin, "rival": ""},
                lead.discovered_at,
                lead.scored_by,
            )
        self.add(at, "found", "found", "found", **source)
        if lead.status == "filtered" and not lead.reviewed_at:
            self.add(at, "filtered", "decisions", "filtered", detail=lead.filtered_reason)
        else:
            self.add(at, "scored", "found", "scored", score=lead.ai_score, by=by)

    def decisions(self) -> None:
        table, column = (FeedbackEvent, "creator_id") if self.creator else (EntityFeedback, "entity_id")
        for row in self.s.scalars(select(table).filter_by(**{column: self.lead.id})):
            self.add(row.created_at, f"decision:{row.id}", "decisions", row.action, self.names.get(row.user_id, ""),
                     detail=row.note, reason=row.reason_code, taken_back=row.undone)  # fmt: skip

    def browser(self) -> None:
        column = "creator_id" if self.creator else "entity_id"
        for row in self.s.scalars(select(BrowserSession).filter_by(**{column: self.lead.id})):
            found = [v for v in (*(row.findings.get("emails") or []), row.findings.get("discord")) if v]
            self.add(row.started_at, f"browser:{row.id}", "browser", "browser", detail=", ".join(found),
                     steps=len(row.steps), status=row.status, session=row.id)  # fmt: skip

    def outreach(self, contact_id: int) -> None:
        for m in self.s.scalars(select(OutreachMessage).filter_by(creator_id=contact_id)):
            if m.direction == "in":
                self.add(
                    m.created_at, f"reply:{m.id}", "outreach", "reply", detail=m.body[:280], label=m.classification
                )
                continue
            self.add(m.created_at, f"draft:{m.id}", "outreach", "drafted", detail=m.subject, step=m.step)
            self.add(m.approved_at, f"approved:{m.id}", "outreach", "approved_email", self.names.get(m.approved_by, ""))
            self.add(m.sent_at, f"sent:{m.id}", "outreach", "simulated" if m.dry_run else "sent", detail=m.subject)
        for p in self.s.scalars(select(PromoCampaign).filter_by(creator_id=contact_id)):
            self.add(p.created_at, f"booked:{p.id}", "outreach", "booked", price=p.price, currency=p.currency)
            self.add(p.live_at, f"live:{p.id}", "checks", "live")
            for shot in self.s.scalars(select(PromoSnapshot).filter_by(promo_id=p.id).where(PromoSnapshot.taken_at.is_not(None))):  # fmt: skip
                self.add(shot.taken_at, f"check:{shot.id}", "checks", "check", detail=shot.detail, label=shot.label,
                         status=shot.status, views=shot.views)  # fmt: skip

    def notes(self) -> None:
        column = "creator_id" if self.creator else "entity_id"
        for n in self.s.scalars(select(LeadNote).filter_by(**{column: self.lead.id}).where(LeadNote.body != "")):
            self.add(n.created_at, f"note:{n.id}", "notes", "note", n.author_name, detail=n.body[:280], pinned=n.pinned)
            if n.version > 1:
                self.add(n.updated_at, f"edit:{n.id}", "notes", "note_edited", n.author_name, detail=n.body[:280])

    def audit(self, contact_id: int | None) -> None:
        kind = "creator" if self.creator else self.lead.entity_type
        targets = [(kind, str(self.lead.id))]
        if contact_id and not self.creator:
            targets.append(("creator", str(contact_id)))
        for entity_type, entity_id in targets:
            for row in self.s.scalars(
                select(AuditLog).where(
                    AuditLog.workspace_id == self.lead.workspace_id,
                    AuditLog.entity_type == entity_type,
                    AuditLog.entity_id == entity_id,
                    AuditLog.action.in_(AUDITED),
                )
            ):
                group, type_ = AUDITED[row.action]
                self.add(row.created_at, f"audit:{row.id}", group, type_, row.actor, **(row.detail or {}))

    def selections(self) -> None:
        """Tags that were put on many leads at once. Decisions made that way have rows of their own."""
        kind = "creator" if self.creator else "entity"
        mine = select(AuditLog).where(
            AuditLog.workspace_id == self.lead.workspace_id,
            AuditLog.action == "lead.bulk",
            AuditLog.entity_type == kind,
        )
        names = {"tag": "tagged", "untag": "untagged", "undo tag": "untagged", "undo untag": "tagged"}
        for row in self.s.scalars(mine.order_by(AuditLog.id.desc()).limit(500)):
            detail = row.detail or {}
            if detail.get("did") in names and self.lead.id in detail.get("ids", ()):
                tag = find_tag(self.s, row.workspace_id, detail["tag"])
                name = tag.name if tag else detail["tag"]
                self.add(row.created_at, f"audit:{row.id}", "decisions", names[detail["did"]], row.actor, tag=name)

    def all(self) -> list[Event]:
        contact = self.lead.id if self.creator else self.lead.contact_id
        self.found()
        self.decisions()
        self.browser()
        if contact:
            self.outreach(contact)
        self.notes()
        self.audit(contact)
        self.selections()
        order = {"found": 0, "scored": 1}  # these two share a moment
        return sorted(self.events, key=lambda e: (e["at"], order.get(e["type"], 2), e["id"]), reverse=True)


def timeline(
    s: Session, lead: Creator | Entity, kind: str = "", cursor: str = "", limit: int = 100, oldest: bool = False
) -> dict[str, Any]:
    events = [e for e in _Timeline(s, lead).all() if not kind or e["kind"] == kind]
    if oldest:
        events.reverse()
    start = next((i + 1 for i, e in enumerate(events) if e["id"] == cursor), 0) if cursor else 0
    page = events[start : start + limit]
    more = start + limit < len(events)
    return {"items": page, "has_more": more, "next_cursor": page[-1]["id"] if more and page else None}
