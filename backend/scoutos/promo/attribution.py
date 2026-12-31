"""What each promo really cost per person who stayed, and which traits the best ones share."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import AIFeedbackRule, Creator, PromoCampaign, TelemetryEvent, Workspace
from ..outreach.negotiation import money

MIN_PROMOS, CHEAPER = 4, 0.7


def _ratio(a: float, b: float) -> float | None:
    return round(a / b, 2) if b else None


def results(s: Session, workspace: Workspace) -> list[dict[str, Any]]:
    """One row per promo that has gone live, cheapest retained user first."""
    counts: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    rows = s.execute(
        select(
            TelemetryEvent.promo_id,
            TelemetryEvent.event_type,
            func.count(func.distinct(TelemetryEvent.user_hash)),
        )
        .where(TelemetryEvent.workspace_id == workspace.id, TelemetryEvent.promo_id.is_not(None))
        .group_by(TelemetryEvent.promo_id, TelemetryEvent.event_type)
    )
    for promo_id, kind, users in rows:
        counts[promo_id][kind] = users
    revenue = dict(
        s.execute(
            select(TelemetryEvent.promo_id, func.sum(TelemetryEvent.value))
            .where(
                TelemetryEvent.workspace_id == workspace.id,
                TelemetryEvent.event_type == "revenue",
                TelemetryEvent.currency == workspace.currency,
            )
            .group_by(TelemetryEvent.promo_id)
        ).all()
    )
    out = []
    for promo in s.scalars(
        select(PromoCampaign)
        .where(PromoCampaign.workspace_id == workspace.id, PromoCampaign.status != "cancelled")
        .options(selectinload(PromoCampaign.creator))
    ):
        c = counts[promo.id]
        if not promo.live_at and not c:
            continue
        signups, d1, d7 = int(c["signup"]), int(c["retained_d1"]), int(c["retained_d7"])
        earned = round(revenue.get(promo.id) or 0, 2)
        out.append(
            {
                "promo_id": promo.id,
                "creator_id": promo.creator_id,
                "title": promo.creator.title,
                "price": promo.price,
                "signups": signups,
                "retained_d1": d1,
                "retained_d7": d7,
                "revenue": earned,
                "cost_per_signup": _ratio(promo.price, signups),
                "cost_per_retained": _ratio(promo.price, d7),
                "return": _ratio(earned, promo.price),
            }
        )
    return sorted(out, key=lambda r: (r["cost_per_retained"] is None, r["cost_per_retained"] or 0, -r["signups"]))


def tier(subscribers: int, fmt: str = "") -> str:
    if fmt == "shorts" or subscribers < 20_000:
        return "micro"
    return "mid" if subscribers < 100_000 else "anchor"


SIZES = {"micro": "under 20K subscribers", "mid": "20K to 100K subscribers", "anchor": "over 100K subscribers"}
TRAITS: dict[str, Callable[[PromoCampaign, Creator], str]] = {
    "size": lambda p, c: f"channels with {SIZES[tier(c.subscribers)]}",
    "format": lambda p, c: {"shorts": "Shorts", "dedicated": "dedicated videos"}.get(p.format, "integrations"),
    "engagement": lambda p, c: "channels with engagement above 5%" if c.engagement_rate >= 0.05 else "",
    "source": lambda p, c: "creators who promoted a competitor before" if c.source_type == "competitor_match" else "",
}


def learn_traits(s: Session, workspace: Workspace) -> int:
    """Turn promo results into standing advice for the scoring committee. Replaces earlier advice from results."""
    paid = [r for r in results(s, workspace) if r["price"] > 0 and r["signups"] > 0]
    old = {
        r.pattern: r
        for r in s.scalars(select(AIFeedbackRule).filter_by(workspace_id=workspace.id, kind="trait", source="learned"))
    }
    promos = {
        p.id: p for p in s.scalars(select(PromoCampaign).where(PromoCampaign.id.in_(r["promo_id"] for r in paid)))
    }
    current: dict[str, tuple[str, int]] = {}
    if len(paid) >= MIN_PROMOS:
        for name, read in TRAITS.items():
            groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
            for r in paid:
                promo = promos[r["promo_id"]]
                groups[read(promo, promo.creator)].append(r)
            for label, rows in groups.items():
                rest = [r for r in paid if r not in rows]
                if not label or len(rows) < 2 or len(rest) < 2:
                    continue
                mine, theirs = (
                    _ratio(sum(r["price"] for r in g), sum(r["retained_d7"] for r in g)) for g in (rows, rest)
                )
                if mine is None or (theirs is not None and mine > CHEAPER * theirs):
                    continue
                kpi = workspace.kpi_label or "user"
                other = f", against {money(theirs, workspace.currency)} elsewhere" if theirs else ""
                text = (
                    f"Prefer {label}: {money(mine, workspace.currency)} per retained {kpi}{other} ({len(rows)} promos)"
                )
                current[f"{name}:{label}"[:300]] = (text, len(rows))
    changed = 0
    for pattern, (text, evidence) in current.items():
        if rule := old.pop(pattern, None):
            rule.description, rule.evidence_count = text, evidence  # a rule someone switched off stays off
            continue
        s.add(
            AIFeedbackRule(
                workspace_id=workspace.id,
                kind="trait",
                field="promo",
                pattern=pattern,
                description=text,
                source="learned",
                evidence_count=evidence,
                created_at=utcnow(),
            )
        )
        record(s, workspace.id, "learning", f"Learned from promo results: {text}", "success")
        changed += 1
    for stale in old.values():
        s.delete(stale)
        changed += 1
    if changed:
        emit(s, workspace.id, "rules", {})
    return changed
