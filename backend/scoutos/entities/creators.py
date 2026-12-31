"""Creators found by a plugin join the same pipeline as those found on YouTube."""

from __future__ import annotations

import re
from collections.abc import Callable

from ..context import AppContext
from ..db.models import Workspace
from ..discovery.pipeline import CycleResult, Pipeline
from ..discovery.source import ChannelData, VideoData
from .schemas import EntityDraft


def _number(value: object) -> int:
    try:
        return max(0, int(float(str(value))))
    except ValueError:
        return 0


def _channel(d: EntityDraft, platform: str) -> ChannelData:
    a, c = d.attributes, d.contacts
    notes = [str(a.get("description", d.subtitle)), f"Business email: {c.email}" if c.email else "", c.discord]
    notes += [f"{name}.com/{value}" for name, value in c.socials.items() if name in ("twitter", "instagram")]
    return ChannelData(
        platform_id=d.external_id[:120],
        title=d.title[:200],
        handle=str(a.get("handle", ""))[:120],
        description="\n".join(filter(None, notes)),
        url=d.url[:400],
        avatar_url=str(a.get("avatar_url", ""))[:600],
        country=d.country,
        language=str(a.get("language", ""))[:12],
        subscribers=_number(a.get("subscribers", a.get("followers", 0))),
        total_views=_number(a.get("total_views", 0)),
        video_count=_number(a.get("video_count", 0)),
        platform=platform,
    )


def ingest_creators(
    ctx: AppContext, workspace: Workspace, source: str, drafts: list[EntityDraft], stop: Callable[[], bool]
) -> CycleResult:
    """Filters, fraud checks, scoring and storage all happen in the existing creator pipeline."""
    pipeline = Pipeline(ctx, workspace, ctx.source(workspace), stop)
    result = CycleResult(seen=len(drafts))
    by_platform: dict[str, list[EntityDraft]] = {}
    for d in drafts:
        name = re.sub(r"[^a-z0-9]", "", str(d.attributes.get("platform", "")).lower())[:20]
        by_platform.setdefault(name if name and name != "entity" else "web", []).append(d)
    for platform, group in by_platform.items():
        if platform == "youtube" and pipeline.source:
            part = pipeline.evaluate_ids([d.external_id for d in group], source_type=source[:30])
        else:
            platform = "web" if platform == "youtube" else platform
            fresh = set(pipeline.unknown_ids([d.external_id for d in group], platform))
            channels = [_channel(d, platform) for d in group if d.external_id in fresh]
            sized = [c for c in channels if pipeline.in_range(c)]
            videos: dict[str, list[VideoData]] = {}
            start = CycleResult(seen=len(group), new=len(channels), skipped=len(channels) - len(sized))
            part = pipeline.evaluate_all(sized, videos, start, None, source[:30])
        for name in ("new", "skipped", "filtered", "queued"):
            setattr(result, name, getattr(result, name) + getattr(part, name))
        result.stopped = result.stopped or part.stopped
    return result
