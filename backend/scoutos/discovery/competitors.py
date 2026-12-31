"""Spot creators who already promote a rival, and go looking for more of them."""

from __future__ import annotations

import re
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.activity import record
from ..core.clock import utcnow
from ..db.models import Competitor, Workspace
from ..learning.rules import contains
from .source import ChannelData, VideoData

PROMO_BOOST = 15


def active(s: Session, workspace_id: int) -> list[Competitor]:
    return list(s.scalars(select(Competitor).filter_by(workspace_id=workspace_id, active=True)))


def match(
    competitors: list[Competitor], channel: ChannelData, videos: list[VideoData]
) -> tuple[Competitor, str] | None:
    """The first rival promoted by this channel, with where the evidence was found."""
    places = [(f"\u201c{v.title}\u201d", f"{v.title}\n{v.description}".lower()) for v in videos]
    places.append(("the channel description", "\n".join([channel.description, *channel.links]).lower()))
    for competitor in competitors:
        for where, text in places:
            if any(d and re.search(rf"(?<![\w-]){re.escape(d.lower())}(?![\w-])", text) for d in competitor.domains):
                return competitor, where
            if any(k and contains(text, k) for k in competitor.keywords):
                return competitor, where
    return None


def scan(ctx: AppContext, workspace: Workspace, competitor_id: int, should_stop: Callable[[], bool]) -> int:
    """One search for videos that mention the rival. Costs one search and a few general units."""
    from .pipeline import Pipeline

    with ctx.db.session() as s:
        competitor = s.get(Competitor, competitor_id)
        if not competitor or competitor.workspace_id != workspace.id:
            return 0
        terms = [competitor.name, *competitor.domains, *competitor.keywords]
        competitor.last_scanned_at = utcnow()
        # Rotate through the brand name, its domains and its phrases on successive scans.
        term = terms[utcnow().timetuple().tm_yday % len(terms)]
        record(s, workspace.id, "search", f"Looking for creators who promote {competitor.name}")
    source = ctx.source(workspace)
    if source is None:
        return 0
    region = (workspace.target_regions or [""])[0]
    language = (workspace.target_languages or [""])[0]
    page = source.search(f"{term} sponsor", region, language, None)
    result = Pipeline(ctx, workspace, source, should_stop).evaluate_ids(page.channel_ids, source_type="competitor_scan")
    return result.queued
