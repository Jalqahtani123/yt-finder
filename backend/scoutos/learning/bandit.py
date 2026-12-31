"""Which search to run next: Thompson sampling over each query's approval record."""

from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.clock import utcnow
from ..db.models import Campaign, Query

RETIRE_MIN_REVIEWS, RETIRE_BELOW = 8, 0.15
BOOST_MIN_REVIEWS, BOOST_ABOVE = 4, 0.6


def precision(query: Query) -> float | None:
    reviewed = query.approved + query.rejected
    return query.approved / reviewed if reviewed else None


def refresh_status(s: Session, query: Query) -> None:
    """Boost winners and retire losers after each review. Paused queries stay paused."""
    if query.status == "paused":
        return
    reviewed, score = query.approved + query.rejected, precision(query)
    before = query.status
    if score is not None and reviewed >= RETIRE_MIN_REVIEWS and score < RETIRE_BELOW:
        query.status = "retired"
    elif score is not None and reviewed >= BOOST_MIN_REVIEWS and score >= BOOST_ABOVE:
        query.status = "boosted"
    else:
        query.status = "active"
    if query.status != before and query.status in ("retired", "boosted"):
        verb = "Retired" if query.status == "retired" else "Boosted"
        record(
            s,
            query.workspace_id,
            "learning",
            f"{verb} the search \u201c{query.text}\u201d at {score:.0%} approval over {reviewed} reviews",
        )


def pick_query(s: Session, workspace_id: int, rng: random.Random | None = None) -> Query | None:
    rng = rng or random.Random()
    paused = select(Campaign.id).where(Campaign.workspace_id == workspace_id, Campaign.status != "active")
    queries = s.scalars(
        select(Query).where(
            Query.workspace_id == workspace_id,
            Query.status.in_(("active", "boosted")),
            Query.campaign_id.is_(None) | Query.campaign_id.not_in(paused),
        )
    ).all()
    if not queries:
        return None
    fresh = utcnow() - timedelta(hours=6)

    def draw(query: Query) -> float:
        sample = rng.betavariate(1 + query.approved, 1 + query.rejected)
        if query.status == "boosted":
            sample *= 1.25
        if query.runs == 0:
            sample += 0.35  # try everything once before settling
        elif query.last_run_at and query.last_run_at > fresh:
            sample *= 0.5  # the same search rarely returns new channels within hours
        return sample

    return max(queries, key=draw)
