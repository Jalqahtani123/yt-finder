"""Lookalike expansion: an approval leads to the creator's featured channels and collaborators."""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert

from ..context import AppContext
from ..core.activity import record
from ..db.models import Creator, CreatorLink, Workspace
from ..youtube.contacts import collab_mentions
from .pipeline import CycleResult, Pipeline

log = logging.getLogger(__name__)
MAX_FEATURED = 15
MAX_MENTIONS = {False: 5, True: 10}  # a strong fit is worth more lookups


def expand(
    ctx: AppContext, workspace: Workspace, creator_id: int, strong: bool, should_stop: Callable[[], bool]
) -> CycleResult | None:
    source = ctx.source(workspace)
    with ctx.db.session() as s:
        creator = s.get(Creator, creator_id)
        if source is None or not creator or creator.platform != "youtube" or creator.status != "approved":
            return None
        if s.scalar(select(CreatorLink.id).filter_by(source_id=creator_id, crawled=True).limit(1)):
            return None
        title, platform_id = creator.title, creator.platform_id
        handles = collab_mentions(
            *(f"{v.title}\n{v.description}" for v in creator.videos), creator.description, exclude=creator.handle
        )[: MAX_MENTIONS[strong]]
    edges = dict.fromkeys(source.featured_channels(platform_id)[:MAX_FEATURED], "featured")
    for handle in handles:
        found = source.channel_by_handle(handle)
        if found and found.platform_id != platform_id:
            edges[found.platform_id] = "mention"  # a named collaborator is the stronger signal
    if not edges:
        return None
    with ctx.db.session() as s:
        for ref, kind in edges.items():
            s.execute(
                insert(CreatorLink)
                .values(workspace_id=workspace.id, source_id=creator_id, target_ref=ref, kind=kind, crawled=True)
                .on_conflict_do_nothing()
            )
        record(s, workspace.id, "graph", f"{title} led to {len(edges)} connected channels", creator_id=creator_id)
    try:
        return Pipeline(ctx, workspace, source, should_stop).evaluate_ids(list(edges), source_type="lookalike")
    finally:
        link_targets(ctx, workspace.id)


def link_targets(ctx: AppContext, workspace_id: int) -> None:
    """Point edges at creators that now exist."""
    target = (
        select(Creator.id)
        .where(
            Creator.workspace_id == workspace_id,
            Creator.platform == "youtube",
            Creator.platform_id == CreatorLink.target_ref,
        )
        .scalar_subquery()
    )
    with ctx.db.session() as s:
        s.execute(
            update(CreatorLink)
            .where(
                CreatorLink.workspace_id == workspace_id,
                CreatorLink.target_id.is_(None),
                CreatorLink.kind.in_(("featured", "mention")),
            )
            .values(target_id=target)
            .execution_options(synchronize_session=False)
        )
