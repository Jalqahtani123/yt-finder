"""The scout loop. One background thread serves every workspace that is running."""

from __future__ import annotations

import logging
import threading
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from ..context import AppContext
from ..core.activity import record
from ..core.clock import iso, utcnow
from ..core.events import Event, emit
from ..db.models import Competitor, Query, SystemState, Workspace
from ..learning.bandit import pick_query
from ..youtube.client import YouTubeError
from ..youtube.quota import QuotaExhausted
from . import connectors, lookalike
from .competitors import scan
from .connectors import ConnectorError
from .pipeline import CycleResult, Pipeline

log = logging.getLogger(__name__)
Task = Callable[[Workspace, Callable[[], bool]], object]
RIVAL_SCAN_EVERY = timedelta(days=1)
CONNECTOR_EVERY = timedelta(hours=6)


class EngineError(RuntimeError):
    """A user-correctable reason the engine cannot run."""


class ScoutEngine:
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self._wake = threading.Condition()
        self._requested: list[int] = []
        self._tasks: deque[tuple[int, Task]] = deque()
        self._due: dict[int, datetime] = {}
        self._active: int | None = None
        self._cancel = threading.Event()
        self._closing = False
        self.problems: dict[int, str] = {}  # what keeps a workspace's scouting from working, until it works again
        self._thread: threading.Thread | None = None
        ctx.bus.on("creator.approved", self._on_approved)

    # Lifecycle -----------------------------------------------------------------

    def start_thread(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="scout-engine", daemon=True)
        self._thread.start()

    def shutdown(self, timeout: float = 8.0) -> None:
        self._closing = True
        self._cancel.set()
        with self._wake:
            self._wake.notify_all()
        if self._thread:
            self._thread.join(timeout)

    def submit(self, workspace_id: int, task: Task) -> None:
        """Run a job on the engine thread, between cycles, whether or not scouting is on."""
        with self._wake:
            self._tasks.append((workspace_id, task))
            self._wake.notify_all()

    def _on_approved(self, event: Event) -> None:
        creator_id, strong = event.data["creator_id"], bool(event.data.get("strong"))
        self.submit(event.workspace_id, lambda w, stop: lookalike.expand(self.ctx, w, creator_id, strong, stop))

    # Controls ------------------------------------------------------------------

    def _set_running(self, workspace_id: int, running: bool) -> None:
        with self.ctx.db.session() as s:
            workspace = s.get_one(Workspace, workspace_id)
            workspace.settings = {**workspace.settings, "engine_running": running}
            record(s, workspace_id, "engine", "Scouting started" if running else "Scouting paused")

    def start(self, workspace: Workspace) -> None:
        self.check_ready(workspace)
        self._set_running(workspace.id, True)
        self._due[workspace.id] = utcnow()
        self._notify(workspace.id)

    def pause(self, workspace: Workspace) -> None:
        self._set_running(workspace.id, False)
        self._due.pop(workspace.id, None)
        if workspace.id in self._requested:
            self._requested.remove(workspace.id)
        if self._active == workspace.id:
            self._cancel.set()
        self._notify(workspace.id)

    def run_once(self, workspace: Workspace) -> None:
        self.check_ready(workspace)
        with self._wake:
            if self._active == workspace.id or workspace.id in self._requested:
                raise EngineError("A cycle is already running")
            self._requested.append(workspace.id)
        self._notify(workspace.id)

    def _switched_off(self, workspace: Workspace) -> bool:
        plugins = self.ctx.services.get("plugins")
        if not plugins:
            return False
        with self.ctx.db.session() as s:
            return not plugins.is_enabled(s, workspace, "youtube-scout")

    def check_ready(self, workspace: Workspace) -> None:
        if self._switched_off(workspace):
            raise EngineError("YouTube Scout is off. Turn it on in Plugins first")
        if self.ctx.source(workspace) is None:
            raise EngineError("Connect a YouTube API key in Integrations first")
        with self.ctx.db.session() as s:
            if not s.scalar(select(Query.id).where(Query.workspace_id == workspace.id).limit(1)):
                raise EngineError("Add at least one search in Learning Lab first")

    def status(self, workspace: Workspace) -> dict[str, Any]:
        cycling = self._active == workspace.id or workspace.id in self._requested
        running = bool(workspace.settings.get("engine_running"))
        return {
            "running": running,
            "cycling": cycling,
            "next_run_at": iso(self._due.get(workspace.id)) if running and not cycling else None,
        }

    def _notify(self, workspace_id: int) -> None:
        with self._wake:
            self._wake.notify_all()
        self.ctx.bus.publish(Event("engine", workspace_id, {}))

    # Loop ----------------------------------------------------------------------

    def _next(self) -> tuple[int | None, float]:
        """The workspace to run now, or how long to sleep."""
        if self._requested:
            return self._requested[0], 0
        with self.ctx.db.session() as s:
            running = [w.id for w in s.scalars(select(Workspace)) if w.settings.get("engine_running")]
        now = utcnow()
        for workspace_id in running:
            self._due.setdefault(workspace_id, now)
        due = sorted((self._due[w], w) for w in running)
        if due and due[0][0] <= now:
            return due[0][1], 0
        return None, min(30.0, (due[0][0] - now).total_seconds()) if due else 30.0

    def _loop(self) -> None:
        while not self._closing:
            if self._tasks:
                self._run_task(*self._tasks.popleft())
                continue
            try:
                workspace_id, wait = self._next()
            except Exception:
                log.exception("Engine could not read its schedule")
                workspace_id, wait = None, 10.0
            if workspace_id is None:
                with self._wake:
                    if not self._closing and not self._requested and not self._tasks:
                        self._wake.wait(max(wait, 0.2))
                continue
            with self._wake:
                self._active = workspace_id
                if workspace_id in self._requested:
                    self._requested.remove(workspace_id)
            self._cancel.clear()
            self.ctx.bus.publish(Event("engine", workspace_id, {}))
            try:
                self.cycle(workspace_id)
            finally:
                self._active = None
                self.ctx.bus.publish(Event("engine", workspace_id, {}))

    def _run_task(self, workspace_id: int, task: Task) -> None:
        with self.ctx.db.session() as s:
            workspace = s.get(Workspace, workspace_id)
        if workspace:
            self._cancel.clear()
            self._guarded(workspace_id, lambda: task(workspace, lambda: self._closing))

    def _guarded(self, workspace_id: int, work: Callable[[], object]) -> datetime | None:
        """Turn failures into activity entries. Returns when to resume if a daily quota ran out."""
        try:
            work()
            self.problems.pop(workspace_id, None)
        except QuotaExhausted as exc:
            self._fail(workspace_id, f"{exc}. Scouting resumes then.", level="warning")
            return exc.resets_at
        except YouTubeError as exc:
            if exc.status in (400, 401, 403):  # asking again changes nothing before someone looks at the key
                self.problems[workspace_id] = "refused"
            self._fail(workspace_id, f"YouTube request failed: {exc}")
        except ConnectorError as exc:
            self._fail(workspace_id, str(exc), level="warning")
        except Exception as exc:
            log.exception("Scout work failed")
            self._fail(
                workspace_id, f"The cycle stopped on an unexpected error ({type(exc).__name__}). See the server log."
            )
        return None

    def _side_jobs(self, workspace: Workspace) -> None:
        """Work that rides along with a cycle: one overdue rival scan and any overdue platform."""
        now = utcnow()
        with self.ctx.db.session() as s:
            rival = s.scalar(
                select(Competitor)
                .where(
                    Competitor.workspace_id == workspace.id,
                    Competitor.active,
                    Competitor.last_scanned_at.is_(None) | (Competitor.last_scanned_at < now - RIVAL_SCAN_EVERY),
                )
                .order_by(Competitor.last_scanned_at)
                .limit(1)
            )
            due = []
            for name in connectors.enabled(workspace):
                last = s.get(SystemState, connectors.state_key(workspace.id, name))
                if not last or last.updated_at < now - CONNECTOR_EVERY:
                    due.append(name)
        for name in due:
            if not self._cancel.is_set():
                self._guarded(workspace.id, lambda n=name: connectors.run(self.ctx, workspace, n, self._cancel.is_set))
        if rival and not self._cancel.is_set():
            scan(self.ctx, workspace, rival.id, self._cancel.is_set)

    def cycle(self, workspace_id: int) -> CycleResult | None:
        """Run one search end to end. Errors become activity entries, never a dead thread."""
        next_due = utcnow() + timedelta(minutes=self.ctx.settings.cycle_interval_minutes)
        result: CycleResult | None = None

        def work() -> None:
            nonlocal result
            with self.ctx.db.session() as s:
                workspace = s.get_one(Workspace, workspace_id)
                query = pick_query(s, workspace_id)
            source = self.ctx.source(workspace)
            if self._switched_off(workspace):
                self._fail(workspace_id, "YouTube Scout is off, so scouting is paused", pause=True)
                return
            if source is None:
                self._fail(workspace_id, "No YouTube API key is connected, so scouting is paused", pause=True)
                return
            if query is None:
                self._fail(workspace_id, "Every search is retired or paused. Add one in Learning Lab.", pause=True)
                return
            result = Pipeline(self.ctx, workspace, source, self._cancel.is_set).run_query(query)
            with self.ctx.db.session() as s:
                summary = (
                    f"Cycle {'stopped' if result.stopped else 'finished'}: {result.queued} queued, "
                    f"{result.filtered} filtered, {result.skipped} out of range"
                )
                record(s, workspace_id, "cycle", summary, "success" if result.queued else "info", **vars(result))
                emit(s, workspace_id, "cycle", vars(result))
            if not result.stopped:
                self._side_jobs(workspace)

        self._due[workspace_id] = self._guarded(workspace_id, work) or next_due
        return result

    def _fail(self, workspace_id: int, message: str, level: str = "error", pause: bool = False) -> None:
        with self.ctx.db.session() as s:
            record(s, workspace_id, "engine", message, level)
            if pause:
                workspace = s.get_one(Workspace, workspace_id)
                workspace.settings = {**workspace.settings, "engine_running": False}
