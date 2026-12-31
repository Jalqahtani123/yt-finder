"""The creator finders that predate plugins, presented as plugins. They run the original pipeline, unchanged."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from ..context import AppContext
from ..db.models import Workspace
from ..discovery import connectors
from ..discovery.pipeline import CycleResult, Pipeline
from .runner import PluginFailure

# Plugin ID -> the integration that holds its credentials.
HOSTED = {"youtube-scout": "youtube", "twitch-scout": "twitch", "kick-scout": "kick", "tiktok-scout": "tiktok"}


def connected(ctx: AppContext, workspace: Workspace, plugin_id: str) -> bool:
    provider = HOSTED[plugin_id]
    if provider == "youtube":
        return ctx.source(workspace) is not None
    with ctx.db.session() as s:
        return bool(ctx.store.credentials(s, workspace.id, provider))


def _youtube(ctx: AppContext, workspace: Workspace, query: dict[str, Any], stop: Callable[[], bool]) -> CycleResult:
    source = ctx.source(workspace)
    if source is None:
        raise PluginFailure("Connect a YouTube API key in Integrations first")
    pipeline = Pipeline(ctx, workspace, source, stop)
    text, region = query["query"], query.get("region", "").upper()
    language = query.get("language", "").lower() or next(iter(workspace.target_languages), "")
    pipeline.say("search", f"Searching YouTube for \u201c{text}\u201d")
    return pipeline.evaluate_ids(source.search(text, region, language, None).channel_ids)


def search(
    ctx: AppContext, workspace: Workspace, plugin_id: str, query: dict[str, Any], should_stop: Callable[[], bool]
) -> CycleResult:
    """Runs on the scout engine's thread, so it shares the quota and never overlaps a cycle."""
    provider, finished = HOSTED[plugin_id], threading.Event()
    outcome: dict[str, Any] = {}

    def work(w: Workspace, closing: Callable[[], bool]) -> None:
        try:
            if should_stop():
                return
            stop = lambda: closing() or should_stop()  # noqa: E731
            if provider == "youtube":
                outcome["result"] = _youtube(ctx, w, query, stop)
            else:
                outcome["result"] = CycleResult(queued=connectors.run(ctx, w, provider, stop))
        except Exception as exc:
            outcome["error"] = exc
            raise  # the engine turns it into an activity entry
        finally:
            finished.set()

    if not ctx.engine:
        raise PluginFailure("The scout engine is not running")
    ctx.engine.submit(workspace.id, work)
    while not finished.wait(0.5):
        if should_stop():
            raise PluginFailure("Stopped")
    if error := outcome.get("error"):
        raise PluginFailure(str(error)[:300] or type(error).__name__)
    return outcome.get("result") or CycleResult(stopped=True)
