"""The weekly summary, as Markdown."""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..db.models import (
    IS_CREATOR,
    AIFeedbackRule,
    Creator,
    Entity,
    EntityFeedback,
    FeedbackEvent,
    OutreachMessage,
    PromoCampaign,
    Workspace,
)
from ..learning.metrics import NEGATIVE, POSITIVE
from ..outreach.negotiation import money
from ..promo.attribution import results
from ..promo.budget import pacing

PACE = {
    "over_budget": "over budget",
    "ahead": "spending faster than planned",
    "behind": "spending slower than planned",
    "on_pace": "on pace",
    "no_dates": "no end date set",
}


def _others(count, since: datetime) -> list[str]:
    """One line for places, businesses and the rest, if there were any."""
    found = count(Entity, Entity.discovered_at >= since, Entity.status != "filtered")
    if not found:
        return []
    window = (EntityFeedback.created_at >= since, EntityFeedback.undone.is_(False))
    good, bad = (count(EntityFeedback, EntityFeedback.action.in_(a), *window) for a in (POSITIVE, NEGATIVE))
    waiting = count(Entity, Entity.status == "pending")
    return [f"- {found} places, businesses and other finds: {good} approved, {bad} rejected, {waiting} waiting"]


def build(s: Session, workspace: Workspace, now: datetime | None = None) -> str:
    now = now or utcnow()
    since = now - timedelta(days=7)

    def count(model, *where) -> int:
        return s.scalar(select(func.count(model.id)).where(model.workspace_id == workspace.id, *where)) or 0

    window = (FeedbackEvent.created_at >= since, FeedbackEvent.undone.is_(False))
    good = count(FeedbackEvent, FeedbackEvent.action.in_(POSITIVE), *window)
    bad = count(FeedbackEvent, FeedbackEvent.action.in_(NEGATIVE), *window)
    found = count(Creator, IS_CREATOR, Creator.found_at >= since, Creator.status != "filtered")
    avoided = count(Creator, Creator.found_at >= since, Creator.filtered_rule_id.is_not(None))
    pending = count(Creator, IS_CREATOR, Creator.status == "pending")
    sent = count(
        OutreachMessage, OutreachMessage.sent_at >= since, OutreachMessage.direction == "out", OutreachMessage.step == 0
    )
    replies = count(
        OutreachMessage,
        OutreachMessage.created_at >= since,
        OutreachMessage.direction == "in",
        OutreachMessage.classification != "AUTO_REPLY",
    )
    booked = count(PromoCampaign, PromoCampaign.created_at >= since, PromoCampaign.status != "cancelled")
    precision = f" ({100 * good / (good + bad):.0f}% precision)" if good + bad else ""
    lines = [
        f"# {workspace.name}: week to {now:%d %B %Y}",
        "",
        "## Scouting",
        f"- {found} creators found, {avoided} skipped by filters",
        f"- {good} approved, {bad} rejected{precision}",
        f"- {pending} waiting for review",
        *_others(count, since),
        "",
        "## Outreach",
        f"- {sent} first emails, {replies} replies, {booked} booked",
    ]
    top = s.scalars(
        select(Creator)
        .where(Creator.workspace_id == workspace.id, IS_CREATOR, Creator.status == "pending")
        .order_by(Creator.ai_score.desc())
        .limit(3)
    ).all()
    if top:
        lines += [
            "",
            "## Review these first",
            *(f"- {c.title}: score {c.ai_score}, {c.subscribers:,} subscribers" for c in top),
        ]
    best = [r for r in results(s, workspace) if r["cost_per_retained"]][:3]
    if best:
        kpi = workspace.kpi_label or "user"
        lines += ["", "## Best promos"]
        lines += [
            f"- {r['title']}: {money(r['cost_per_retained'], workspace.currency)} per retained {kpi}, "
            f"{r['signups']} signups"
            for r in best
        ]
    alerts = s.scalars(select(PromoCampaign).filter_by(workspace_id=workspace.id, guard_status="alert").limit(5)).all()
    if alerts:
        lines += ["", "## Needs attention", *(f"- {p.creator.title}'s sponsored video has a problem" for p in alerts)]
    if budgets := pacing(s, workspace):
        lines += ["", "## Budgets"]
        lines += [
            f"- {b['name']}: {money(b['spent'], workspace.currency)} of {money(b['budget'], workspace.currency)}, "
            f"{PACE[b['state']]}"
            for b in budgets
        ]
    learned = s.scalars(
        select(AIFeedbackRule.description).where(
            AIFeedbackRule.workspace_id == workspace.id,
            AIFeedbackRule.source == "learned",
            AIFeedbackRule.status == "active",
            AIFeedbackRule.created_at >= since,
        )
    ).all()
    if learned:
        lines += ["", "## Learned", *(f"- {d}" for d in learned[:5])]
    return "\n".join(lines) + "\n"
