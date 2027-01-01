"""Starts, tracks and persists browser sessions. Runs on the server's event loop."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
from collections.abc import Callable, Coroutine
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from playwright.async_api import Playwright, async_playwright
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import BrowserSession, Creator, Entity, Workspace
from ..entities.ingest import fill_gaps
from ..entities.schemas import EntityDraft, host_of
from .cobrowse import Refusal
from .install import download, on_this_computer
from .policy import Policy, profile_url
from .session import FINISHED, BrowserAgent

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)
MAX_ACTIVE = 2
CONTROLS = ("pause", "resume", "take_control", "stop")


class BrowserError(RuntimeError):
    """A user-correctable reason a session cannot start."""


class Viewer:
    """One connected watcher. Slow viewers skip frames but never miss a state message."""

    def __init__(self) -> None:
        self.latest: dict[str, dict[str, Any]] = {}  # by type: one state and one cursor position
        self.frame: bytes | None = None
        self.ready = asyncio.Event()

    def offer(self, message: dict[str, Any] | bytes) -> None:
        if isinstance(message, bytes):
            self.frame = message
        else:
            self.latest[message["type"]] = message
        self.ready.set()

    async def next(self) -> tuple[list[dict[str, Any]], bytes | None]:
        await self.ready.wait()
        self.ready.clear()
        messages, frame, self.latest, self.frame = list(self.latest.values()), self.frame, {}, None
        return messages, frame


class BrowserManager:
    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self.loop = asyncio.get_running_loop()
        self.agents: dict[int, BrowserAgent] = {}
        self.serve: Callable[[str], str | None] | None = None  # tests supply pages here
        self.launch_args: list[str] = []
        self._playwright: Playwright | None = None
        self._lock = asyncio.Lock()
        self._downloading = asyncio.Lock()

    def recover(self) -> None:
        """Sessions cut off by a restart cannot be resumed."""
        with self.ctx.db.session() as s:
            s.execute(
                update(BrowserSession)
                .where(BrowserSession.status.not_in(FINISHED))
                .values(status="stopped", ended_at=utcnow())
            )

    def call[T](self, work: Coroutine[Any, Any, T]) -> T:
        """Bridge for request handlers, which run on worker threads."""
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(20)

    def _executables(self) -> list[str]:
        """Browsers to try in order: the configured one, or Playwright's own ("") and then any on this system."""
        if configured := self.ctx.settings.browser_executable_path:
            return [configured]
        return ["", *on_this_computer()]

    async def _download(self) -> None:
        async with self._downloading:  # two sessions must not fetch it twice. The second finds it done.
            await download()

    def policy(self, workspace: Workspace, site: str = "") -> Policy:
        return Policy(self.ctx.settings.browser_extra_domains, demo=workspace.is_demo, site=site)

    def cached(self, s, creator_id: int | None = None, entity_id: int | None = None) -> BrowserSession | None:
        since = utcnow() - timedelta(days=self.ctx.settings.browser_cache_days)
        return s.scalar(
            select(BrowserSession)
            .where(
                BrowserSession.creator_id == creator_id if creator_id else BrowserSession.entity_id == entity_id,
                BrowserSession.status == "done",
                BrowserSession.started_at >= since,
            )
            .order_by(BrowserSession.id.desc())
        )

    async def start(
        self,
        workspace: Workspace,
        creator: Creator | None,
        url: str = "",
        entity: Entity | None = None,
        site: str = "",
        keep_open: bool = False,
    ) -> int:
        """Open a creator's page, an entity's own website, or an address on the allowlist.

        `site` is one more host to allow, for a plugin that has the browser permission. `keep_open` lets people who
        are watching go on asking once the agent has finished.
        """
        if not self.ctx.settings.browser_enabled:
            raise BrowserError("The browser is turned off on this server (BROWSER_ENABLED)")
        serve = self.serve
        if creator and workspace.is_demo:
            from ..demo.pages import DemoSite

            site = DemoSite(creator)
            url, serve = site.url, site.page
        elif creator:
            url = profile_url(creator.platform, creator.url)
        elif entity:
            if not entity.url:
                raise BrowserError("There is no website to open for this one")
            url = entity.url
            if workspace.is_demo and host_of(url).endswith(".example"):
                from ..demo.pages import DemoBusiness

                serve = DemoBusiness(entity).page
        # A person asked to open this entity's site, so that one site joins the allowlist for this session.
        site = host_of(url) if entity else site
        policy = self.policy(workspace, site)
        if not policy.allows(url):
            raise BrowserError("That address is not on the browser allowlist")
        async with self._lock:
            idle = next((a for a in self.agents.values() if a.status == "listening"), None)
            if len(self.agents) >= MAX_ACTIVE and idle and idle.task:  # it has finished its work, so make room
                await idle.stop()
                await asyncio.wait([idle.task], timeout=5)
            if len(self.agents) >= MAX_ACTIVE:
                raise BrowserError(f"{MAX_ACTIVE} sessions are already running. Stop one first.")
            session_id = await asyncio.to_thread(self._create, workspace.id, creator, url, entity)
            agent = BrowserAgent(
                session_id,
                url,
                policy,
                self.ctx.settings.browser_dir / str(session_id),
                self._save,
                llm=await asyncio.to_thread(self.ctx.llm, workspace),
                own_site=site,
                keep_open=keep_open,
                dry_run=self.ctx.settings.dry_run or workspace.is_demo,
                serve=serve,
                launch_args=self.launch_args,
                download=self._download if self.ctx.settings.desktop else None,
            )
            self.agents[session_id] = agent
        agent.task = asyncio.create_task(self._run(agent), name=f"browser-{session_id}")
        return session_id

    async def _run(self, agent: BrowserAgent) -> None:
        try:
            async with self._lock:
                if not self._playwright:
                    self._playwright = await async_playwright().start()
            await agent.run(self._playwright, self._executables())
        except asyncio.CancelledError:
            agent.status = "stopped"
            await self._save(agent)
        except Exception as exc:
            log.exception("Browser session %s could not run", agent.id)
            agent.status, agent.error = "failed", f"The browser could not start ({type(exc).__name__})"
            await self._save(agent)
        finally:
            self.agents.pop(agent.id, None)
            for viewer in agent.viewers:
                viewer.offer(agent.state())

    async def control(self, session_id: int, action: str) -> None:
        await getattr(self._live(session_id), action)()

    def _live(self, session_id: int) -> BrowserAgent:
        agent = self.agents.get(session_id)
        if not agent:
            raise BrowserError("This session has already ended")
        return agent

    async def describe(self, session_id: int, x: float, y: float) -> dict[str, Any] | None:
        try:
            return await self._live(session_id).describe(x, y)
        except Refusal as exc:
            raise BrowserError(str(exc)) from exc

    async def ask(self, session_id: int, text: str, spots: list[int]) -> None:
        try:
            await self._live(session_id).ask(text, spots)
        except Refusal as exc:
            raise BrowserError(str(exc)) from exc

    async def shutdown(self) -> None:
        tasks = [a.task for a in self.agents.values() if a.task]
        for agent in list(self.agents.values()):
            agent.status = "running" if agent.status == "listening" else agent.status  # close at once
            await agent.stop()
        if tasks:
            await asyncio.wait(tasks, timeout=8)
        if self._playwright:
            with contextlib.suppress(Exception):
                await self._playwright.stop()

    # Persistence -----------------------------------------------------------------------

    def _create(self, workspace_id: int, creator: Creator | None, url: str, entity: Entity | None = None) -> int:
        with self.ctx.db.session() as s:
            row = BrowserSession(
                workspace_id=workspace_id,
                creator_id=creator.id if creator else None,
                entity_id=entity.id if entity else None,
                start_url=url,
            )
            s.add(row)
            s.flush()
            who = creator.title if creator else entity.title if entity else url
            record(s, workspace_id, "browser", f"Opened a browser session for {who}", session_id=row.id)
            emit(s, workspace_id, "browser", {"id": row.id})
            return row.id

    async def _save(self, agent: BrowserAgent) -> None:
        await asyncio.to_thread(self._write, agent)

    def _write(self, agent: BrowserAgent) -> None:
        with self.ctx.db.session() as s:
            row = s.get(BrowserSession, agent.id)
            if not row:
                return
            changed = row.status != agent.status
            row.status, row.error, row.current_url = agent.status, agent.error, agent.url[:600]
            row.steps, row.findings = list(agent.steps), dict(agent.findings)
            if agent.status in FINISHED and not row.ended_at:
                row.ended_at = utcnow()
            settled = row.status == "listening" or (changed and row.status == "done")
            if settled and row.creator_id:
                self._apply_findings(s, s.get_one(Creator, row.creator_id), agent.findings)
            if settled and row.entity_id:
                self._fill_entity(s, s.get_one(Entity, row.entity_id), agent.findings)
            if changed:
                emit(s, row.workspace_id, "browser", {"id": row.id, "status": row.status})
                if row.status == "needs_human":
                    record(s, row.workspace_id, "browser", "The browser hit a CAPTCHA and needs a person", "warning",
                           session_id=row.id)  # fmt: skip

    @staticmethod
    def _apply_findings(s: Session, creator: Creator, found: dict[str, Any]) -> None:
        """Fill gaps in the creator's profile. Details already on file are never replaced."""
        creator.emails = list(dict.fromkeys([*creator.emails, *found["emails"]]))
        creator.links = list(dict.fromkeys([*creator.links, *found["links"]]))[:60]
        new = [f for f in ("discord", "twitter", "instagram") if found[f] and not getattr(creator, f)]
        for field in new:
            setattr(creator, field, found[field])
        if not creator.email and creator.emails:
            creator.email = creator.emails[0]
            new.append("email")
        if new:
            message = f"Added {', '.join(new)} for {creator.title}"
            record(s, creator.workspace_id, "browser", message, "success", creator_id=creator.id)
            emit(s, creator.workspace_id, "creator.updated", {"creator_id": creator.id})

    @staticmethod
    def _fill_entity(s: Session, entity: Entity, found: dict[str, Any]) -> None:
        """Fill gaps in an entity's contacts. Details already on file are never replaced."""
        socials = {k: found[k] for k in ("twitter", "instagram") if found.get(k)}
        contacts = {"email": next(iter(found["emails"]), ""), "discord": found["discord"], "socials": socials}
        contacts["phone"] = found.get("phone", "")
        draft = EntityDraft(entity_type=entity.entity_type, title=entity.title, contacts=contacts)
        if fill_gaps(entity, draft):
            record(s, entity.workspace_id, "browser", f"Added contact details for {entity.title}", "success",
                   entity_id=entity.id)  # fmt: skip
            emit(s, entity.workspace_id, "entity.updated", {"ref": f"entity:{entity.id}"})

    def purge(self, days: int = 90) -> int:
        """Delete old replay images. Findings stay in the database."""
        cutoff = utcnow() - timedelta(days=days)
        with self.ctx.db.session() as s:
            old = list(s.scalars(select(BrowserSession.id).where(BrowserSession.started_at < cutoff)))
        folders = [f for i in old if (f := self.ctx.settings.browser_dir / str(i)).is_dir()]
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)
        return len(folders)
