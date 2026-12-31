"""Command Center and Learning Lab numbers for one entity type. Same shapes as `learning/metrics.py`."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.clock import day_start_utc
from ..db.models import Entity, EntityFeedback
from ..learning.metrics import NEGATIVE, POSITIVE, trend_rows


def kpis(s: Session, workspace_id: int, entity_type: str) -> dict[str, Any]:
    mine = (Entity.workspace_id == workspace_id, Entity.entity_type == entity_type)
    by = dict(s.execute(select(Entity.status, func.count()).where(*mine).group_by(Entity.status)).all())
    today = s.scalar(
        select(func.count()).where(*mine, Entity.status != "filtered", Entity.discovered_at >= day_start_utc())
    )
    avoided = s.scalar(select(func.count()).where(*mine, Entity.filtered_rule_id.is_not(None)))
    approved, punished = by.get("approved", 0), by.get("rejected", 0) + by.get("banned", 0)
    return {
        "total_found": sum(n for status, n in by.items() if status != "filtered"),
        "found_today": today or 0,
        "pending": by.get("pending", 0),
        "approved": approved,
        "punished": punished,
        "precision": round(100 * approved / (approved + punished), 1) if approved + punished else None,
        "avoided": avoided or 0,
    }


def trends(s: Session, workspace_id: int, entity_type: str, days: int = 30) -> list[dict[str, Any]]:
    start = day_start_utc() - timedelta(days=days - 1)
    found: Counter = Counter()
    avoided: Counter = Counter()
    for at, status, rule in s.execute(
        select(Entity.discovered_at, Entity.status, Entity.filtered_rule_id).where(
            Entity.workspace_id == workspace_id, Entity.entity_type == entity_type, Entity.discovered_at >= start
        )
    ):
        if status != "filtered":
            found[at.date()] += 1
        elif rule:
            avoided[at.date()] += 1
    good: Counter = Counter()
    bad: Counter = Counter()
    for at, action in s.execute(
        select(EntityFeedback.created_at, EntityFeedback.action)
        .join(Entity, Entity.id == EntityFeedback.entity_id)
        .where(
            EntityFeedback.workspace_id == workspace_id,
            Entity.entity_type == entity_type,
            EntityFeedback.undone.is_(False),
            EntityFeedback.created_at >= start - timedelta(days=7),
        )
    ):
        if action in POSITIVE:
            good[at.date()] += 1
        elif action in NEGATIVE:
            bad[at.date()] += 1
    return trend_rows(start, days, found, avoided, good, bad)


def breakdown(s: Session, workspace_id: int, entity_type: str, column: Any, limit: int = 7) -> list[dict[str, Any]]:
    rows = s.execute(
        select(column, func.count())
        .where(Entity.workspace_id == workspace_id, Entity.entity_type == entity_type, Entity.status != "filtered")
        .group_by(column)
        .order_by(func.count().desc())
    ).all()
    named = [{"key": key or "unknown", "count": n} for key, n in rows]
    if len(named) > limit:
        named = [*named[:limit], {"key": "other", "count": sum(r["count"] for r in named[limit:])}]
    return named


def reasons(s: Session, workspace_id: int, entity_type: str) -> list[dict[str, Any]]:
    rows = s.execute(
        select(EntityFeedback.reason_code, func.count())
        .join(Entity, Entity.id == EntityFeedback.entity_id)
        .where(
            EntityFeedback.workspace_id == workspace_id,
            Entity.entity_type == entity_type,
            EntityFeedback.undone.is_(False),
            EntityFeedback.action.in_(NEGATIVE),
        )
        .group_by(EntityFeedback.reason_code)
        .order_by(func.count().desc())
    ).all()
    return [{"key": key, "count": n} for key, n in rows]
