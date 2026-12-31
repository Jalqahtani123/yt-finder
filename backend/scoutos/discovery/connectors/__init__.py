"""Optional platforms beyond YouTube. Each one is off until it is connected and switched on."""

from __future__ import annotations

from collections.abc import Callable

from ...context import AppContext
from ...core.activity import record
from ...core.clock import utcnow
from ...db.models import SystemState, Workspace
from .base import ConnectorError, PlatformConnector, Profile
from .kick import Kick
from .tiktok import TikTok
from .twitch import Twitch

CONNECTORS: dict[str, type[PlatformConnector]] = {c.id: c for c in (Twitch, Kick, TikTok)}
__all__ = ["CONNECTORS", "ConnectorError", "PlatformConnector", "Profile", "enabled", "run", "state_key"]


def state_key(workspace_id: int, connector: str) -> str:
    return f"connector:{workspace_id}:{connector}"


def enabled(workspace: Workspace) -> list[str]:
    chosen = workspace.settings.get("connectors", {})
    return [name for name in CONNECTORS if chosen.get(name)]


def run(ctx: AppContext, workspace: Workspace, name: str, should_stop: Callable[[], bool]) -> int:
    """Pull one batch from a platform and put it through the same evaluation as YouTube channels."""
    from ..pipeline import CycleResult, Pipeline

    with ctx.db.session() as s:
        credentials = ctx.store.credentials(s, workspace.id, name)
        s.merge(SystemState(key=state_key(workspace.id, name), value={"ran": True}, updated_at=utcnow()))
        if credentials:
            record(s, workspace.id, "search", f"Looking for creators on {CONNECTORS[name].name}")
    if not credentials:
        return 0
    profiles = CONNECTORS[name](credentials, ctx.http).discover(workspace)
    pipeline = Pipeline(ctx, workspace, ctx.source(workspace), should_stop)
    fresh = set(pipeline.unknown_ids([p.channel.platform_id for p in profiles], name))
    chosen = [p for p in profiles if p.channel.platform_id in fresh and pipeline.in_range(p.channel)]
    result = pipeline.evaluate_all(
        [p.channel for p in chosen],
        {p.channel.platform_id: p.videos for p in chosen},
        CycleResult(seen=len(profiles), new=len(fresh)),
        None,
        name,
    )
    return result.queued
