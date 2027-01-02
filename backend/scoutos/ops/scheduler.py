"""Background jobs on one thread. Each job is isolated: a failure is logged and the rest carry on."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core import recovery
from ..core.activity import record
from ..core.clock import utcnow
from ..db.models import ActivityLog, SystemState, Workspace
from ..integrations.chat import Notice
from ..leads.snooze import wake_due
from ..outreach import inbox, sender
from ..promo.attribution import learn_traits
from ..promo.guard import run_checks
from . import transfer
from .backup import create_backup
from .digest import build

log = logging.getLogger(__name__)
TICK_SECONDS = 20
KEEP_ACTIVITY = timedelta(days=90)


class Scheduler:
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self._stop = threading.Event()
        self._beat, self.job = time.monotonic(), ""
        self._thread = threading.Thread(target=self._loop, name="scheduler", daemon=True)

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    @property
    def age(self) -> float:
        """Seconds since it last moved on."""
        return time.monotonic() - self._beat

    @property
    def state(self) -> str:
        return "running" if self.alive and self.age <= 3 * TICK_SECONDS else "stalled"

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=15)

    def _loop(self) -> None:
        while not self._stop.wait(TICK_SECONDS):
            self._beat = time.monotonic()
            self.tick()

    # Due dates live in the database, so a restart neither repeats nor skips a job.

    def _due(self, s: Session, key: str, every: timedelta, now: datetime) -> bool:
        state = s.get(SystemState, f"job:{key}")
        return not state or datetime.fromisoformat(state.value["ran_at"]) <= now - every

    def _run(self, key: str, every: timedelta, now: datetime, job: Callable[[], object]) -> None:
        if self._stop.is_set():
            return
        with self.ctx.db.session() as s:
            if not self._due(s, key, every, now):
                return
            s.merge(SystemState(key=f"job:{key}", value={"ran_at": now.isoformat()}))
        self._beat, self.job = time.monotonic(), key.partition(":")[0]
        try:
            job()
        except Exception as exc:
            log.warning("Job %s failed: %s", key, exc, exc_info=log.isEnabledFor(logging.DEBUG))
            name, _, workspace_id = key.partition(":")
            if workspace_id:
                self._report(int(workspace_id), name, exc)
        finally:
            self._beat, self.job = time.monotonic(), ""

    def _report(self, workspace_id: int, name: str, exc: Exception) -> None:
        """Tell the user once a day, not on every retry."""
        key, now = f"reported:{name}:{workspace_id}", utcnow()
        with self.ctx.db.session() as s:
            state = s.get(SystemState, key)
            if state and state.updated_at > now - timedelta(days=1):
                return
            s.merge(SystemState(key=key, value={}, updated_at=now))
            jobs = {"inbox": "Could not check for replies", "guard": "Could not check sponsored videos"}
            safe = isinstance(exc, RuntimeError)
            detail = f". {exc}" if safe else f" ({type(exc).__name__})"
            record(s, workspace_id, "engine", f"{jobs.get(name, 'A background job failed')}{detail}", "warning")

    def tick(self, now: datetime | None = None) -> None:
        now, ctx = now or utcnow(), self.ctx
        try:
            recovery.expire(ctx)
            transfer.expire(ctx.settings)
            with ctx.db.session() as s:
                wake_due(s, now)
                workspaces = list(s.scalars(select(Workspace)))
            for w in workspaces:
                if ctx.flag(w, "outreach_enabled"):
                    self._run(f"send:{w.id}", timedelta(0), now, lambda w=w: sender.send_due(ctx, w.id, now))
                    self._run(f"inbox:{w.id}", timedelta(minutes=5), now, lambda w=w: inbox.poll(ctx, w, now))
                self._run(f"guard:{w.id}", timedelta(minutes=10), now, lambda w=w: run_checks(ctx, w, now))
                self._run(f"traits:{w.id}", timedelta(hours=12), now, lambda w=w: self._traits(w))
                if now.weekday() == 6 and now.hour >= 9:
                    self._run(f"digest:{w.id}", timedelta(days=1), now, lambda w=w: self.digest(w, now))
            self._run("backup", timedelta(hours=24), now, lambda: create_backup(ctx, now))
            self._run("cleanup", timedelta(hours=24), now, lambda: self._cleanup(now))
        except Exception:
            log.exception("Scheduler tick failed")

    def _traits(self, workspace: Workspace) -> None:
        with self.ctx.db.session() as s:
            learn_traits(s, workspace)

    def digest(self, workspace: Workspace, now: datetime) -> int:
        with self.ctx.db.session() as s:
            markdown = build(s, workspace, now)
        title, _, body = markdown.removeprefix("# ").partition("\n")
        text = body.strip().replace("## ", "").replace("\n- ", "\n\u2022 ")
        notice = Notice(title, text[:3500], f"{self.ctx.settings.public_base_url}/learning", "info")
        return self.ctx.services["notifier"].send(workspace, "digest", notice)

    def _cleanup(self, now: datetime) -> None:
        with self.ctx.db.session() as s:
            s.execute(delete(ActivityLog).where(ActivityLog.created_at < now - KEEP_ACTIVITY))
        self.ctx.services["browser"].purge()
