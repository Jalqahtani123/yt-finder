"""Split a fixed budget across large, mid-size and small creators, and check whether spending is on pace."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..db.models import IS_CREATOR, Campaign, Creator, PromoCampaign, Workspace
from ..outreach.negotiation import fair_price, nice
from .attribution import results, tier

TIERS = ("anchor", "mid", "micro")
DEFAULT_SPLIT = {"anchor": 40.0, "mid": 35.0, "micro": 25.0}
MIN_DEAL = 25.0  # few creators take on a sponsor for less
TRUST = {"verified": 1.0, "needs_review": 0.8, "suspected": 0.2}


def suggested_split(s: Session, workspace: Workspace) -> tuple[dict[str, float], bool]:
    """The default split, shifted towards tiers that have retained people for less. True if results shaped it."""
    spent, kept = dict.fromkeys(TIERS, 0.0), dict.fromkeys(TIERS, 0)
    promos = {p.id: p for p in s.scalars(select(PromoCampaign).filter_by(workspace_id=workspace.id))}
    for r in results(s, workspace):
        promo = promos[r["promo_id"]]
        name = tier(promo.creator.subscribers, promo.format)
        spent[name] += r["price"]
        kept[name] += r["retained_d7"]
    if sum(kept.values()) < 10 or sum(1 for t in TIERS if kept[t]) < 2:
        return dict(DEFAULT_SPLIT), False
    average = sum(spent.values()) / sum(kept.values())
    weights = {
        t: DEFAULT_SPLIT[t] * (min(1.5, max(0.67, average / (spent[t] / kept[t]))) if kept[t] and spent[t] else 1)
        for t in TIERS
    }
    total = sum(weights.values())
    split = {t: round(100 * w / total) for t, w in weights.items()}
    split["mid"] += 100 - sum(split.values())
    return {t: float(v) for t, v in split.items()}, True


def plan(s: Session, workspace: Workspace, budget: float, split: dict[str, float] | None = None) -> dict[str, Any]:
    suggestion, learned = suggested_split(s, workspace)
    split = split or suggestion
    pool: dict[str, list[dict[str, Any]]] = {t: [] for t in TIERS}
    for c in s.scalars(
        select(Creator).where(
            Creator.workspace_id == workspace.id,
            IS_CREATOR,
            Creator.status == "approved",
            Creator.stage.not_in(("booked", "declined")),
        )
    ):
        price = fair_price(workspace, c)
        if price.midpoint <= 0:
            continue
        cost = max(MIN_DEAL, nice(price.midpoint))
        pool[tier(c.subscribers, price.format)].append(
            {
                "creator_id": c.id,
                "title": c.title,
                "format": price.format,
                "cost": cost,
                "views": price.expected_views,
                "score": c.ai_score,
                "_value": price.expected_views * c.ai_score / 100 * TRUST.get(c.integrity_badge, 0.8) / cost,
            }
        )
    tiers, carry = [], 0.0
    for name in TIERS:  # what a tier cannot spend moves down to the next one
        share = budget * split[name] / 100
        left, chosen = share + carry, []
        for item in sorted(pool[name], key=lambda x: -x["_value"]):
            if item["cost"] <= left:
                left -= item["cost"]
                chosen.append({k: v for k, v in item.items() if k != "_value"})
        carry = left
        spend = sum(i["cost"] for i in chosen)
        tiers.append(
            {
                "tier": name,
                "share": split[name],
                "budget": round(share, 2),
                "planned": spend,
                "views": sum(i["views"] for i in chosen),
                "available": len(pool[name]),
                "creators": chosen,
            }
        )
    planned = sum(t["planned"] for t in tiers)
    views = sum(t["views"] for t in tiers)
    return {
        "budget": budget,
        "planned": planned,
        "left": round(budget - planned, 2),
        "views": views,
        "cpm": round(1000 * planned / views, 2) if views else None,
        "tiers": tiers,
        "suggested_split": suggestion,
        "learned": learned,
    }


def pacing(s: Session, workspace: Workspace, today: date | None = None) -> list[dict[str, Any]]:
    today = today or utcnow().date()
    rows = []
    for c in s.scalars(select(Campaign).filter_by(workspace_id=workspace.id).where(Campaign.budget > 0)):
        spent = float(
            s.scalar(
                select(func.coalesce(func.sum(PromoCampaign.price), 0)).where(
                    PromoCampaign.campaign_id == c.id, PromoCampaign.status != "cancelled"
                )
            )
        )
        expected = None
        if c.starts_on and c.ends_on and c.ends_on >= c.starts_on:
            days = (c.ends_on - c.starts_on).days + 1
            gone = min(days, max(0, (today - c.starts_on).days + 1))
            expected = round(c.budget * gone / days, 2)
        state = "over_budget" if spent > c.budget else "no_dates"
        if state != "over_budget" and expected is not None:
            gap = (spent - expected) / c.budget
            state = "ahead" if gap > 0.1 else "behind" if gap < -0.1 else "on_pace"
        rows.append(
            {
                "campaign_id": c.id,
                "name": c.name,
                "budget": c.budget,
                "spent": spent,
                "expected": expected,
                "state": state,
                "days_left": max(0, (c.ends_on - today).days) if c.ends_on else None,
            }
        )
    return rows
