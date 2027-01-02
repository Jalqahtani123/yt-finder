"""The plugin manager: which plugins exist, how each workspace set them up, and running them."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.activity import record
from ..core.clock import iso, utcnow
from ..core.crypto import DecryptionError, mask
from ..core.events import Event
from ..db.models import BrowserSession, Creator, Entity, InstalledPlugin, PluginRun, PluginSetting, Workspace
from ..entities.creators import ingest_creators
from ..entities.ingest import Ingest, fill_gaps
from ..entities.schemas import PLURAL, EntityDraft, host_of
from . import hosted, runner
from .broker import Broker, Refused, Web, build_client
from .installer import Installer, Staged
from .manifest import Manifest, ManifestError, check_values, is_secret, load
from .runner import PluginFailure

log = logging.getLogger(__name__)
BUILTIN = Path(__file__).parent / "builtin"
WORKERS = 2
MAX_RESULTS = 1000
BROWSE_SECONDS = 100
GEO_KEYS = ("lat", "lng", "radius_m")


class PluginError(RuntimeError):
    """A user-correctable reason. The message is safe to show."""


@dataclass
class Loaded:
    manifest: Manifest
    folder: Path
    builtin: bool
    problem: str = ""

    @property
    def id(self) -> str:
        return self.manifest.id

    @property
    def hosted(self) -> bool:
        return self.builtin and self.id in hosted.HOSTED


@dataclass
class Ready:
    """A plugin, with one workspace's settings, about to run."""

    plugin: Loaded
    workspace: Workspace
    config: dict[str, Any]


class PluginService:
    def __init__(self, ctx: AppContext, web: Web | None = None) -> None:
        self.ctx, self.web = ctx, web or Web(build_client(ctx.settings.web_contact))
        self.installer = Installer(ctx.settings.data_dir, self.web)
        self.shared = ctx.settings.data_dir / "plugin-files"
        self._pool = ThreadPoolExecutor(WORKERS, thread_name_prefix="plugin")
        self._cancelled: set[int] = set()
        self._closing = threading.Event()
        self._loaded: dict[str, Loaded] = {}
        self.broken: dict[str, str] = {}
        self.reload()

    @cached_property
    def isolation(self) -> int:
        return runner.isolation()

    # Finding ------------------------------------------------------------------------

    def reload(self) -> None:
        loaded = {}
        for folder in sorted(BUILTIN.iterdir()):
            if (folder / "scoutos-plugin.json").is_file():
                manifest = load(folder)
                loaded[manifest.id] = Loaded(manifest, folder, True)
        broken = {}
        with self.ctx.db.session() as s:
            rows = list(s.scalars(select(InstalledPlugin)))
        for row in rows:
            folder = self.installer.root / row.id
            try:
                manifest = load(folder)
                if manifest.id != row.id or row.id in loaded:
                    raise ManifestError("Its ID does not match")
                if extra := set(manifest.permissions) - set(row.permissions):
                    raise ManifestError(f"It now asks for {', '.join(sorted(extra))}. Install it again to agree")
                loaded[row.id] = Loaded(manifest, folder, False)
            except (ManifestError, OSError) as exc:
                broken[row.id] = str(exc)
        self._loaded, self.broken = loaded, broken

    def get(self, plugin_id: str) -> Loaded:
        if plugin_id in self.broken:
            raise PluginError(f"This plugin cannot run. {self.broken[plugin_id]}")
        if plugin_id not in self._loaded:
            raise PluginError("That plugin is not installed")
        return self._loaded[plugin_id]

    def all(self) -> list[Loaded]:
        return list(self._loaded.values())

    # Settings -----------------------------------------------------------------------

    def _row(self, s: Session, workspace_id: int, plugin_id: str) -> PluginSetting | None:
        return s.scalar(select(PluginSetting).filter_by(workspace_id=workspace_id, plugin_id=plugin_id))

    def _ensure(self, s: Session, workspace_id: int, plugin_id: str) -> PluginSetting:
        row = self._row(s, workspace_id, plugin_id)
        if not row:
            row = PluginSetting(workspace_id=workspace_id, plugin_id=plugin_id, enabled=self.get(plugin_id).builtin)
            s.add(row)
            s.flush()
        return row

    def _on(self, plugin: Loaded, workspace: Workspace, row: PluginSetting | None) -> bool:
        connector = hosted.HOSTED.get(plugin.id)
        if plugin.hosted and connector != "youtube":  # one switch, shared with Settings, Features
            return bool(workspace.settings.get("connectors", {}).get(connector))
        return row.enabled if row else plugin.builtin

    def enabled(self, s: Session, workspace: Workspace, capability: str = "") -> list[Loaded]:
        rows = {r.plugin_id: r for r in s.scalars(select(PluginSetting).filter_by(workspace_id=workspace.id))}
        return [
            p
            for p in self.all()
            if self._on(p, workspace, rows.get(p.id)) and (not capability or capability in p.manifest.capabilities)
        ]

    def is_enabled(self, s: Session, workspace: Workspace, plugin_id: str) -> bool:
        return self._on(self.get(plugin_id), workspace, self._row(s, workspace.id, plugin_id))

    def set_enabled(self, s: Session, workspace: Workspace, plugin_id: str, on: bool) -> None:
        plugin = self.get(plugin_id)
        connector = hosted.HOSTED.get(plugin_id)
        if plugin.hosted and connector != "youtube":
            chosen = {**workspace.settings.get("connectors", {}), connector: on}
            workspace.settings = {**workspace.settings, "connectors": chosen}
        self._ensure(s, workspace.id, plugin_id).enabled = on

    def _secrets(self, row: PluginSetting | None) -> dict[str, Any]:
        return self.ctx.crypto.decrypt_json(row.secrets_enc) if row else {}

    def save_config(self, s: Session, workspace: Workspace, plugin_id: str, values: dict[str, Any]) -> None:
        schema = self.get(plugin_id).manifest.config_schema
        row = self._ensure(s, workspace.id, plugin_id)
        try:
            secrets = self._secrets(row)
        except DecryptionError:  # the key was rotated: the user is entering them again
            secrets = {}
        fields = schema["properties"]
        secrets |= {k: v for k, v in values.items() if k in fields and is_secret(fields[k]) and v}  # empty = keep
        plain = {k: v for k, v in values.items() if k in fields and not is_secret(fields[k])}
        clean = check_values(schema, {**plain, **secrets})
        row.config = {k: v for k, v in clean.items() if not is_secret(fields[k])}
        row.secrets_enc = self.ctx.crypto.encrypt_json({k: v for k, v in clean.items() if is_secret(fields[k])})
        row.status, row.status_message = "untested", ""

    def _config(self, plugin: Loaded, row: PluginSetting | None) -> dict[str, Any]:
        values = {**(row.config if row else {}), **self._secrets(row)}
        return check_values(plugin.manifest.config_schema, values)

    def prepare(self, s: Session, workspace: Workspace, plugin_id: str, need: str = "") -> Ready:
        plugin = self.get(plugin_id)
        name = plugin.manifest.name
        if need and need not in plugin.manifest.capabilities:
            raise PluginError(f"{name} cannot {need}")
        row = self._row(s, workspace.id, plugin_id)
        if need and not self._on(plugin, workspace, row):
            raise PluginError(f"{name} is off. Turn it on in Plugins first")
        try:
            return Ready(plugin, workspace, self._config(plugin, row))
        except ManifestError as exc:
            raise PluginError(f"Set up {name} first. {exc}") from exc
        except DecryptionError as exc:
            raise PluginError(f"{exc} Enter the settings for {name} again.") from exc

    def view(self, s: Session, workspace: Workspace) -> list[dict[str, Any]]:
        rows = {r.plugin_id: r for r in s.scalars(select(PluginSetting).filter_by(workspace_id=workspace.id))}
        installed = {r.id: r for r in s.scalars(select(InstalledPlugin))}
        connections = {i["id"]: i for i in self.ctx.store.catalog(s, workspace)}
        result = []
        for p in self.all():
            row, origin, m = rows.get(p.id), installed.get(p.id), p.manifest
            on, health, message = self._on(p, workspace, row), "ready", row.status_message if row else ""
            values, secrets = dict(row.config) if row else {}, {}
            try:
                secrets = self._secrets(row)
                check_values(m.config_schema, {**values, **secrets})
            except (ManifestError, DecryptionError) as exc:
                health, message = "needs_setup", str(exc)
            connection = hosted.HOSTED.get(p.id) if p.hosted else None
            if connection and not (workspace.is_demo and connection == "youtube"):
                link = connections[connection]
                if not link["configured"]:
                    health, message = "needs_setup", f"Connect {link['name']} in Integrations"
                elif link["status"] == "error":
                    health, message = "error", link["status_message"]
            if health == "ready" and row and row.status == "error":
                health = "error"
            result.append(
                m.model_dump(exclude={"entry", "sdk"})
                | {
                    "builtin": p.builtin,
                    "connection": connection,
                    "enabled": on,
                    "health": health if on else "off",
                    "message": message,
                    "tested": bool(row and row.status == "ok"),
                    "latency_ms": row.latency_ms if row else None,
                    "last_checked_at": iso(row.last_checked_at) if row else None,
                    "values": values | {k: mask(str(v)) for k, v in secrets.items()},
                    "source": origin.source if origin else "",
                    "checksum": origin.checksum if origin else "",
                    "installed_at": iso(origin.created_at) if origin else None,
                }
            )
        for plugin_id, problem in self.broken.items():
            result.append(
                {
                    "id": plugin_id, "name": plugin_id, "version": installed[plugin_id].version, "builtin": False,
                    "health": "broken", "message": problem, "enabled": False, "category": "source", "author": "",
                    "description": "", "permissions": [], "capabilities": [], "source": installed[plugin_id].source,
                }
            )  # fmt: skip
        return result

    def entity_schemas(self, s: Session, workspace: Workspace) -> list[dict[str, Any]]:
        return [p.manifest.entity_schema.model_dump() for p in self.enabled(s, workspace) if p.manifest.entity_schema]

    def actions(self, s: Session, workspace: Workspace) -> list[dict[str, Any]]:
        """Buttons for the review queue, the map and the command palette."""
        found = []
        for p in self.enabled(s, workspace):
            schema = p.manifest.entity_schema
            base = {"plugin_id": p.id, "plugin": p.manifest.name}
            kind = schema.entity_type if schema else ""
            if "enrich" in p.manifest.capabilities:
                found.append({**base, "id": "enrich", "label": "", "confirm": "", "entity_type": ""})
            for a in schema.actions if schema else []:
                found.append({**base, "id": a.id, "label": a.label, "confirm": a.confirm, "entity_type": kind})
        return found

    # Installing ---------------------------------------------------------------------

    def preview(self, staged: Staged) -> dict[str, Any]:
        m = staged.manifest
        if m.id in self._loaded and self._loaded[m.id].builtin:
            raise PluginError(f"{m.id} is the ID of a built-in plugin")
        with self.ctx.db.session() as s:
            old = s.get(InstalledPlugin, m.id)
        return {
            "token": staged.token,
            "manifest": m.model_dump(exclude={"entry", "sdk"}),
            "checksum": staged.checksum,
            "files": staged.files,
            "source": staged.source,
            "replaces": old.version if old else None,
            "new_permissions": sorted(set(m.permissions) - set(old.permissions)) if old else [],
        }

    def install(self, s: Session, workspace: Workspace, token: str, user_id: int | None) -> Manifest:
        staged = self.installer.staged(token)
        self.preview(staged)
        m = staged.manifest
        self.installer.install(staged)
        row = s.get(InstalledPlugin, m.id) or InstalledPlugin(id=m.id, installed_by=user_id)
        row.version, row.source, row.checksum = m.version, staged.source[:400], staged.checksum
        row.permissions = list(m.permissions)
        s.add(row)
        s.commit()
        self.reload()
        self._ensure(s, workspace.id, m.id).enabled = True
        return m

    def uninstall(self, s: Session, plugin_id: str) -> None:
        """Removes the code and every workspace's settings. What it found stays."""
        row = s.get(InstalledPlugin, plugin_id)
        if not row:
            raise PluginError("Built-in plugins can be turned off, not removed")
        for setting in s.scalars(select(PluginSetting).filter_by(plugin_id=plugin_id)):
            s.delete(setting)
        s.delete(row)
        s.commit()
        self.installer.remove(plugin_id)
        self.reload()

    # Running ------------------------------------------------------------------------

    def _call(self, ready: Ready, op: str, data: dict[str, Any], stop: Callable[[], bool] | None = None, **kw) -> Any:
        p, w = ready.plugin, ready.workspace
        simulate = self.ctx.settings.dry_run or w.is_demo
        stop = stop or self._closing.is_set
        browse = lambda url: self._browse(w, url, stop)  # noqa: E731
        broker = Broker(self.web, p.manifest, ready.config, simulate, stop, browse)
        shared = None
        if "filesystem_readonly" in p.manifest.permissions:
            self.shared.mkdir(parents=True, exist_ok=True)
            shared = self.shared
        kw.setdefault("timeout", p.manifest.timeout_seconds)
        return runner.run(p.folder, p.manifest, op, data, ready.config, broker, simulate=simulate, shared=shared,
                          should_stop=stop, **kw)  # fmt: skip

    def _browse(self, workspace: Workspace, url: str, stop: Callable[[], bool]) -> dict[str, Any]:
        from ..browser.manager import BrowserError

        manager = self.ctx.services.get("browser")
        if not manager:
            raise Refused("The live browser is not available")
        try:
            session_id = manager.call(manager.start(workspace, None, url, site=host_of(url)))
        except BrowserError as exc:
            raise Refused(str(exc)) from exc
        deadline = time.monotonic() + BROWSE_SECONDS
        while session_id in manager.agents and time.monotonic() < deadline and not stop():
            time.sleep(0.4)
        with self.ctx.db.session() as s:
            row = s.get_one(BrowserSession, session_id)
            if row.status not in ("done", "stopped", "failed"):
                raise Refused("The live browser session is still waiting for a person")
            if row.status == "failed":
                raise Refused(row.error or "The page did not open")
            return {"url": row.current_url, **row.findings}

    def test(self, s: Session, workspace: Workspace, plugin_id: str) -> dict[str, Any]:
        ready = self.prepare(s, workspace, plugin_id)
        s.rollback()
        began = time.monotonic()
        try:
            if ready.plugin.hosted:
                ok = hosted.connected(self.ctx, workspace, plugin_id)
                message = "Connected" if ok else "Connect its account in Integrations first"
            else:
                ok, message = True, str(self._call(ready, "test", {}, timeout=60))[:300]
        except PluginFailure as exc:
            ok, message = False, str(exc)
        latency = round((time.monotonic() - began) * 1000)
        self._mark(workspace.id, plugin_id, ok, message, latency)
        return {"ok": ok, "message": message, "latency_ms": latency}

    def _mark(self, workspace_id: int, plugin_id: str, ok: bool, message: str, latency: int | None = None) -> None:
        with self.ctx.db.session() as s:
            row = self._ensure(s, workspace_id, plugin_id)
            row.status, row.status_message, row.last_checked_at = "ok" if ok else "error", message[:500], utcnow()
            row.latency_ms = latency if latency is not None else row.latency_ms

    def start(
        self,
        s: Session,
        workspace: Workspace,
        plugin_id: str,
        values: dict[str, Any],
        user_id: int | None = None,
        trigger: str = "manual",
        goal: str = "",
    ) -> int:
        """Check the input, then search in the background. Results arrive as events. Returns the run's ID."""
        ready = self.prepare(s, workspace, plugin_id, "search")
        try:
            query = check_values(ready.plugin.manifest.input_schema, values)
        except ManifestError as exc:
            raise PluginError(str(exc)) from exc
        shown = {k: f"({len(v):,} characters)" if isinstance(v, str) and len(v) > 600 else v for k, v in query.items()}
        goal = goal or " ".join(str(query[k]) for k in ("query", "category", "goal") if query.get(k))
        run = PluginRun(workspace_id=workspace.id, plugin_id=plugin_id, input=shown, user_id=user_id, trigger=trigger,
                        goal=goal[:300])  # fmt: skip
        s.add(run)
        s.commit()
        self._pool.submit(self._search, run.id, ready, query, goal)
        self._announce(run.id)
        return run.id

    def cancel(self, run_id: int) -> None:
        self._cancelled.add(run_id)

    def _announce(self, run_id: int, message: str | None = None, **changes: Any) -> None:
        with self.ctx.db.session() as s:
            run = s.get(PluginRun, run_id)
            if not run:
                return
            for key, value in changes.items():
                setattr(run, key, value)
            if message is not None:
                run.message = message[:500]
            s.flush()
            self.ctx.bus.publish(Event("plugin.run", run.workspace_id, run_out(run)))

    def _search(self, run_id: int, ready: Ready, query: dict[str, Any], goal: str) -> None:
        p, workspace = ready.plugin, ready.workspace
        stop = lambda: self._closing.is_set() or run_id in self._cancelled  # noqa: E731
        counts: dict[str, int] = {}
        try:
            if stop():
                raise PluginFailure("Stopped")
            self._announce(run_id, status="running")
            self._say(workspace.id, "search", f"{p.manifest.name} is looking{f' for {goal}' if goal else ''}")
            if p.hosted:
                done = hosted.search(self.ctx, workspace, p.id, query, stop)
                counts, many = {"found": done.seen, "queued": done.queued, "filtered": done.filtered}, "creators"
            else:
                counts, many = self._collect(run_id, ready, query, goal, stop)
            status, message = "stopped" if stop() else "done", self._summary(many, counts)
        except PluginFailure as exc:
            status, message = "stopped" if str(exc) == "Stopped" else "failed", str(exc)
        except Exception as exc:
            log.exception("Plugin run %s failed", run_id)
            status, message = "failed", f"Unexpected error ({type(exc).__name__}). See the server log."
        self._cancelled.discard(run_id)
        self._announce(run_id, message, status=status, ended_at=utcnow(), **counts)
        if status != "stopped":
            self._mark(workspace.id, p.id, status == "done", "" if status == "done" else message)
        level = {"done": "success" if counts.get("queued") else "info", "failed": "error"}.get(status, "info")
        self._say(workspace.id, "cycle", f"{p.manifest.name}: {message}", level)

    def _collect(self, run_id: int, ready: Ready, query: dict[str, Any], goal: str, stop: Callable[[], bool]):
        p, workspace = ready.plugin, ready.workspace
        ingest = Ingest(self.ctx, workspace, p.id, goal, run_id, self._scorer(workspace, p, goal))
        creators: list[EntityDraft] = []
        problems: list[str] = []
        kinds: set[str] = set()

        def take(raw: dict[str, Any]) -> None:
            if ingest.tally.seen + len(creators) >= MAX_RESULTS:
                raise PluginFailure(f"Stopped after {MAX_RESULTS:,} results")
            try:
                d = EntityDraft.model_validate(raw)
            except (ValidationError, TypeError) as exc:
                ingest.tally.invalid += 1
                first = exc.errors()[0] if isinstance(exc, ValidationError) else {"loc": (), "msg": str(exc)}
                problems.append(f"{'.'.join(map(str, first['loc']))}: {first['msg']}")
                return
            kinds.add(d.entity_type)
            if d.entity_type == "creator":
                creators.append(d)
            else:
                ingest.add(d)

        failure = None
        try:
            self._call(ready, "search", query, stop, on_entity=take, on_progress=lambda t: self._announce(run_id, t))
        except PluginFailure as exc:  # keep what arrived before it broke
            failure = exc
        ingest.flush()
        tally = ingest.tally
        counts = {"found": tally.seen, "queued": tally.queued, "filtered": tally.filtered,
                  "duplicates": tally.duplicates}  # fmt: skip
        if creators:
            done = ingest_creators(self.ctx, workspace, p.id, creators, stop)
            counts["found"] += len(creators)
            counts["queued"] += done.queued
            counts["filtered"] += done.filtered + done.skipped
            counts["duplicates"] += len(creators) - done.new
        if problems:
            log.warning("Plugin %s sent %s unusable results. First: %s", p.id, len(problems), problems[0])
        if failure:
            if any(counts.values()):
                self._announce(run_id, **counts)
            raise failure
        if problems and not counts["found"]:
            raise PluginFailure(f"None of its {len(problems)} results could be used. First problem: {problems[0]}")
        return counts, PLURAL[kinds.pop()] if len(kinds) == 1 else "results"

    @staticmethod
    def _summary(many: str, counts: dict[str, int]) -> str:
        if not counts.get("found"):
            return "Found nothing this time"
        noun = many if counts["found"] != 1 else "result"
        parts = [f"{counts['found']:,} {noun} seen", f"{counts['queued']} joined the queue"]
        if counts.get("duplicates"):
            parts.append(f"{counts['duplicates']} already known")
        if counts.get("filtered"):
            parts.append(f"{counts['filtered']} filtered out")
        return ", ".join(parts)

    def _say(self, workspace_id: int, kind: str, message: str, level: str = "info") -> None:
        with self.ctx.db.session() as s:
            record(s, workspace_id, kind, message, level)

    def _scorer(self, workspace: Workspace, source: Loaded, goal: str):
        """A scorer plugin for this type, if one is on, decides instead of the built-in scoring."""
        kind = source.manifest.entity_schema.entity_type if source.manifest.entity_schema else ""
        with self.ctx.db.session() as s:
            options = [
                p for p in self.enabled(s, workspace, "score")
                if not p.manifest.entity_schema or p.manifest.entity_schema.entity_type == kind
            ]  # fmt: skip
            try:
                ready = self.prepare(s, workspace, options[0].id, "score") if options else None
            except PluginError:
                ready = None
        if not ready:
            return None

        def score(drafts: list[EntityDraft]) -> list[tuple[int, str, str] | None]:
            try:
                rows = self._call(ready, "score", {"entities": [d.model_dump() for d in drafts], "goal": goal})
                return [
                    (max(0, min(100, int(r["score"]))), str(r.get("reason", ""))[:600], ready.plugin.manifest.name[:80])
                    for r in rows
                ] + [None] * (len(drafts) - len(rows))  # fmt: skip
            except (PluginFailure, KeyError, TypeError, ValueError) as exc:
                log.warning("Scorer %s failed: %s", ready.plugin.id, exc)
                return [None] * len(drafts)

        return score

    # One result at a time -----------------------------------------------------------

    def _subject(self, s: Session, workspace_id: int, ref: str) -> Entity | Creator:
        kind, _, number = ref.partition(":")
        model = {"entity": Entity, "creator": Creator}.get(kind)
        row = s.get(model, int(number)) if model and number.isdigit() else None
        if not row or row.workspace_id != workspace_id:
            raise PluginError("That result no longer exists")
        return row

    @staticmethod
    def _as_input(row: Entity | Creator) -> dict[str, Any]:
        if isinstance(row, Creator):
            socials = {k: v for k, v in (("twitter", row.twitter), ("instagram", row.instagram)) if v}
            return EntityDraft(
                entity_type="creator", external_id=row.platform_id, title=row.title, subtitle=row.handle, url=row.url,
                country=row.country, contacts={"email": row.email, "discord": row.discord, "socials": socials},
                attributes={"platform": row.platform, "subscribers": row.subscribers, "language": row.spoken_language},
            ).model_dump()  # fmt: skip
        from ..entities.rules import as_draft

        return as_draft(row).model_dump()

    def act(self, s: Session, workspace: Workspace, plugin_id: str, action: str, ref: str) -> dict[str, Any]:
        """Run `enrich` or one of the plugin's own actions on one result."""
        enriching = action == "enrich"
        ready = self.prepare(s, workspace, plugin_id, "enrich" if enriching else "action")
        m = ready.plugin.manifest
        if not enriching and action not in {a.id for a in (m.entity_schema.actions if m.entity_schema else [])}:
            raise PluginError(f"{m.name} has no such action")
        data = self._as_input(self._subject(s, workspace.id, ref))
        s.rollback()  # nothing is held open while the plugin works
        try:
            if not enriching:
                return {"message": self._call(ready, "action", {"action": action, "entity": data}), "changed": False}
            found = self._call(ready, "enrich", data)
        except PluginFailure as exc:
            raise PluginError(str(exc)) from exc
        try:
            draft = EntityDraft.model_validate({**{k: data[k] for k in ("entity_type", "external_id", "title")}, **found,
                                                "entity_type": data["entity_type"], "title": data["title"]})  # fmt: skip
        except ValidationError as exc:
            raise PluginError(f"{m.name} sent details ScoutOS cannot use") from exc
        changed = self._apply(s, self._subject(s, workspace.id, ref), draft)
        s.commit()
        title = data["title"]
        message = f"Added details to {title}" if changed else f"{m.name} found nothing new for {title}"
        return {"message": message, "changed": changed}

    def _apply(self, s: Session, row: Entity | Creator, draft: EntityDraft) -> bool:
        from ..browser.manager import BrowserManager
        from ..core.events import emit

        if isinstance(row, Creator):
            c = draft.contacts
            before = (row.email, row.discord, row.twitter, row.instagram, list(row.links))
            BrowserManager._apply_findings(
                s, row, {"emails": [c.email] if c.email else [], "links": [draft.url] if draft.url else [],
                         "discord": c.discord, "twitter": c.socials.get("twitter", ""),
                         "instagram": c.socials.get("instagram", "")},
            )  # fmt: skip
            return before != (row.email, row.discord, row.twitter, row.instagram, list(row.links))
        changed = fill_gaps(row, draft, refresh=True)
        if changed:
            emit(s, row.workspace_id, "entity.updated", {"ref": f"entity:{row.id}"})
        return changed

    def export(
        self, s: Session, workspace: Workspace, plugin_id: str, entities: list[dict[str, Any]]
    ) -> dict[str, str]:
        ready = self.prepare(s, workspace, plugin_id, "export")
        s.rollback()
        try:
            made = self._call(ready, "export", {"entities": entities})
        except PluginFailure as exc:
            raise PluginError(str(exc)) from exc
        return {"name": str(made["name"])[:120], "mime": str(made["mime"])[:100], "content": str(made["content"])}

    # Lifecycle ----------------------------------------------------------------------

    def recover(self) -> None:
        self.installer.clean(everything=True)
        with self.ctx.db.session() as s:
            s.execute(
                update(PluginRun)
                .where(PluginRun.status.in_(("queued", "running")))
                .values(status="stopped", ended_at=utcnow(), message="ScoutOS restarted during this run")
            )

    def shutdown(self) -> None:
        self._closing.set()
        self._pool.shutdown(wait=True, cancel_futures=True)
        self.web.close()


BUSY = re.compile(r"\b(429|502|503|504)\b|server is busy|took too long|timed out|too many requests", re.I)


def problem_of(run: PluginRun) -> str | None:
    """A failure that has a better answer than its message: a public server that asks for a break."""
    return "busy" if run.status == "failed" and BUSY.search(run.message or "") else None


def run_out(run: PluginRun) -> dict[str, Any]:
    fields = ("id", "plugin_id", "trigger", "input", "goal", "status", "message", "found", "queued", "filtered",
              "duplicates")  # fmt: skip
    area = {k: run.input[k] for k in GEO_KEYS} if all(run.input.get(k) is not None for k in GEO_KEYS) else None
    return {f: getattr(run, f) for f in fields} | {
        "area": area,
        "problem": problem_of(run),
        "created_at": iso(run.created_at),
        "ended_at": iso(run.ended_at),
    }
