"""KPI and trend queries for the dashboard and Learning Lab."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..core.clock import day_start_utc, utcnow
from ..db.models import IS_CREATOR, Creator, FeedbackEvent

POSITIVE = ("approve", "strong_approve")
NEGATIVE = ("reject", "ban")
VISIBLE = and_(Creator.status != "filtered", IS_CREATOR)


def kpis(s: Session, workspace_id: int) -> dict[str, Any]:
    by_status = dict(
        s.execute(
            select(Creator.status, func.count())
            .where(Creator.workspace_id == workspace_id, IS_CREATOR)
            .group_by(Creator.status)
        ).all()
    )
    found_today = s.scalar(
        select(func.count()).where(Creator.workspace_id == workspace_id, VISIBLE, Creator.found_at >= day_start_utc())
    )
    approved = by_status.get("approved", 0)
    punished = by_status.get("rejected", 0) + by_status.get("banned", 0)
    avoided = s.scalar(
        select(func.count()).where(Creator.workspace_id == workspace_id, Creator.filtered_rule_id.is_not(None))
    )
    return {
        "total_found": sum(n for status, n in by_status.items() if status != "filtered"),
        "found_today": found_today or 0,
        "pending": by_status.get("pending", 0),
        "approved": approved,
        "punished": punished,
        "precision": round(100 * approved / (approved + punished), 1) if approved + punished else None,
        "avoided": avoided or 0,
    }


def trends(s: Session, workspace_id: int, days: int = 30) -> list[dict[str, Any]]:
    """Per-day counts plus precision over a rolling 7-day window (blank below 3 reviews)."""
    today = day_start_utc()
    start = today - timedelta(days=days - 1)
    found: Counter = Counter()
    avoided: Counter = Counter()
    for found_at, status, rule_id in s.execute(
        select(Creator.found_at, Creator.status, Creator.filtered_rule_id).where(
            Creator.workspace_id == workspace_id, IS_CREATOR, Creator.found_at >= start
        )
    ):
        if status != "filtered":
            found[found_at.date()] += 1
        elif rule_id:
            avoided[found_at.date()] += 1
    good: Counter = Counter()
    bad: Counter = Counter()
    for created_at, action in s.execute(
        select(FeedbackEvent.created_at, FeedbackEvent.action).where(
            FeedbackEvent.workspace_id == workspace_id,
            FeedbackEvent.undone.is_(False),
            FeedbackEvent.created_at >= start - timedelta(days=7),
        )
    ):
        if action in POSITIVE:
            good[created_at.date()] += 1
        elif action in NEGATIVE:
            bad[created_at.date()] += 1
    return trend_rows(start, days, found, avoided, good, bad)


def trend_rows(
    start: datetime, days: int, found: Counter, avoided: Counter, good: Counter, bad: Counter
) -> list[dict[str, Any]]:
    rows = []
    for offset in range(days):
        day = (start + timedelta(days=offset)).date()
        window = [day - timedelta(days=n) for n in range(7)]
        up, down = sum(good[d] for d in window), sum(bad[d] for d in window)
        rows.append(
            {
                "day": day.isoformat(),
                "found": found[day],
                "approved": good[day],
                "punished": bad[day],
                "avoided": avoided[day],
                "precision": round(100 * up / (up + down), 1) if up + down >= 3 else None,
            }
        )
    return rows


def breakdown(s: Session, workspace_id: int, column, limit: int = 7) -> list[dict[str, Any]]:
    rows = s.execute(
        select(column, func.count())
        .where(Creator.workspace_id == workspace_id, VISIBLE)
        .group_by(column)
        .order_by(func.count().desc())
    ).all()
    named = [{"key": key or "unknown", "count": count} for key, count in rows]
    if len(named) > limit:
        rest = sum(r["count"] for r in named[limit:])
        named = [*named[:limit], {"key": "other", "count": rest}]
    return named


def rejection_reasons(s: Session, workspace_id: int) -> list[dict[str, Any]]:
    rows = s.execute(
        select(FeedbackEvent.reason_code, func.count())
        .where(
            FeedbackEvent.workspace_id == workspace_id,
            FeedbackEvent.undone.is_(False),
            FeedbackEvent.action.in_(NEGATIVE),
        )
        .group_by(FeedbackEvent.reason_code)
        .order_by(func.count().desc())
    ).all()
    return [{"key": key, "count": count} for key, count in rows]


def approved_since(s: Session, workspace_id: int, days: int) -> int:
    return (
        s.scalar(
            select(func.count()).where(
                FeedbackEvent.workspace_id == workspace_id,
                FeedbackEvent.action.in_(POSITIVE),
                FeedbackEvent.undone.is_(False),
                FeedbackEvent.created_at >= utcnow() - timedelta(days=days),
            )
        )
        or 0
    )
