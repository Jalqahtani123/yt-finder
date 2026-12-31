"""The plugin manager and its runs. Installing and configuring needs an admin; running needs a reviewer."""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select

from ..core.deps import Admin, Reviewer, Viewer
from ..core.events import emit
from ..db.models import Entity, PluginRun
from ..entities.schemas import EntityType
from ..plugins.installer import MAX_ZIP, Staged
from ..plugins.manifest import ManifestError
from ..plugins.service import PluginError, PluginService, run_out

router = APIRouter(prefix="/api/plugins", tags=["plugins"])


def service(c: Viewer) -> PluginService:
    return c.ctx.services["plugins"]


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(422 if isinstance(exc, ManifestError) else 409, str(exc))


def _changed(c: Admin, plugin_id: str) -> None:
    emit(c.db, c.ws, "plugins", {"id": plugin_id})
    c.db.commit()


@router.get("")
def list_plugins(c: Viewer) -> dict[str, Any]:
    plugins = service(c)
    return {
        "items": plugins.view(c.db, c.workspace),
        "actions": plugins.actions(c.db, c.workspace),
        "isolated": plugins.isolation > 0,
        "map": {"tile_url": c.ctx.settings.map_tile_url, "attribution": c.ctx.settings.map_attribution},
        "dry_run": c.ctx.settings.dry_run or c.workspace.is_demo,
    }


# Runs come before /{plugin_id} so that "runs" is never read as a plugin's ID.


@router.get("/runs")
def list_runs(c: Viewer, plugin_id: str = "", entity_type: str = "") -> list[dict[str, Any]]:
    query = select(PluginRun).where(PluginRun.workspace_id == c.ws)
    if plugin_id:
        query = query.where(PluginRun.plugin_id == plugin_id)
    if entity_type:
        kinds = {
            p.id
            for p in service(c).all()
            if p.manifest.entity_schema and p.manifest.entity_schema.entity_type == entity_type
        }
        seen = select(Entity.run_id).where(Entity.workspace_id == c.ws, Entity.entity_type == entity_type)
        query = query.where(
            or_(PluginRun.plugin_id.in_(kinds), PluginRun.id.in_(seen.where(Entity.run_id.is_not(None))))
        )
    rows = c.db.scalars(query.order_by(PluginRun.id.desc()).limit(40)).all()
    decided: dict[int, dict[str, int]] = {}
    types: dict[int, str] = {}
    for run_id, kind, status, n in c.db.execute(
        select(Entity.run_id, Entity.entity_type, Entity.status, func.count())
        .where(Entity.run_id.in_([r.id for r in rows]))
        .group_by(Entity.run_id, Entity.entity_type, Entity.status)
    ):
        marks = decided.setdefault(run_id, {})
        marks[status] = marks.get(status, 0) + n
        types[run_id] = kind
    result = []
    for r in rows:
        marks = decided.get(r.id, {})
        counts = {"approved": marks.get("approved", 0), "rejected": marks.get("rejected", 0) + marks.get("banned", 0)}
        result.append(run_out(r) | counts | {"entity_type": types.get(r.id)})
    return result


@router.post("/runs/{run_id}/cancel", status_code=204)
def cancel_run(run_id: int, c: Reviewer) -> None:
    run = c.get(PluginRun, run_id)
    if run.status in ("queued", "running"):
        service(c).cancel(run.id)


# Installing ------------------------------------------------------------------------


class SourceIn(BaseModel):
    kind: Literal["git", "zip", "folder"]
    location: str = Field(min_length=3, max_length=400)
    ref: str = Field("", max_length=100)
    sha256: str = Field("", pattern=r"^([0-9a-fA-F]{64})?$")


class TokenIn(BaseModel):
    token: str = Field(pattern=r"^[0-9a-f]{32}$")


def _preview(c: Admin, staged: Staged) -> dict[str, Any]:
    return service(c).preview(staged)


@router.post("/inspect")
def inspect(body: SourceIn, c: Admin) -> dict[str, Any]:
    """Download and check a plugin without installing it, so its permissions can be reviewed first."""
    installer = service(c).installer
    c.audit("plugin.inspect", "plugin", None, kind=body.kind, location=body.location)
    c.db.commit()
    try:
        match body.kind:
            case "git":
                staged = installer.from_git(body.location.strip(), body.ref.strip())
            case "zip":
                staged = installer.from_zip_url(body.location.strip(), body.sha256)
            case "folder":
                staged = installer.from_folder(body.location.strip())
        return _preview(c, staged)
    except (ManifestError, PluginError) as exc:
        raise _fail(exc) from exc


@router.post("/upload")
async def upload(request: Request, c: Admin) -> dict[str, Any]:
    """The same check for a ZIP file sent as the request body."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > MAX_ZIP:
            raise HTTPException(413, f"The ZIP is larger than {MAX_ZIP // 1_000_000} MB")
    try:
        staged = await asyncio.to_thread(service(c).installer.from_zip, bytes(data))
        return await asyncio.to_thread(_preview, c, staged)
    except (ManifestError, PluginError) as exc:
        raise _fail(exc) from exc


@router.get("/registry")
def registry(url: str, c: Admin) -> dict[str, Any]:
    c.db.rollback()
    try:
        return service(c).installer.registry(url.strip())
    except ManifestError as exc:
        raise _fail(exc) from exc


@router.post("/install", status_code=201)
def install(body: TokenIn, c: Admin) -> dict[str, str]:
    try:
        m = service(c).install(c.db, c.workspace, body.token, c.user.id)
    except (ManifestError, PluginError) as exc:
        raise _fail(exc) from exc
    c.audit("plugin.install", "plugin", m.id, version=m.version, permissions=list(m.permissions))
    _changed(c, m.id)
    return {"id": m.id, "name": m.name, "version": m.version}


# One plugin ------------------------------------------------------------------------


class ToggleIn(BaseModel):
    enabled: bool


class ValuesIn(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class RunIn(ValuesIn):
    goal: str = Field("", max_length=300)
    trigger: Literal["manual", "map"] = "manual"


class ActionIn(BaseModel):
    ref: str = Field(pattern=r"^(entity|creator):\d+$")


@router.patch("/{plugin_id}", status_code=204)
def toggle(plugin_id: str, body: ToggleIn, c: Admin) -> None:
    try:
        service(c).set_enabled(c.db, c.workspace, plugin_id, body.enabled)
    except PluginError as exc:
        raise _fail(exc) from exc
    c.audit("plugin.toggle", "plugin", plugin_id, enabled=body.enabled)
    _changed(c, plugin_id)


@router.put("/{plugin_id}/config", status_code=204)
def configure(plugin_id: str, body: ValuesIn, c: Admin) -> None:
    try:
        service(c).save_config(c.db, c.workspace, plugin_id, body.values)
    except (PluginError, ManifestError) as exc:
        raise _fail(exc) from exc
    c.audit("plugin.configure", "plugin", plugin_id, fields=sorted(body.values))
    _changed(c, plugin_id)


@router.post("/{plugin_id}/test")
def test(plugin_id: str, c: Admin) -> dict[str, Any]:
    try:
        result = service(c).test(c.db, c.workspace, plugin_id)
    except PluginError as exc:
        raise _fail(exc) from exc
    _changed(c, plugin_id)
    return result


@router.delete("/{plugin_id}", status_code=204)
def uninstall(plugin_id: str, c: Admin) -> None:
    try:
        service(c).uninstall(c.db, plugin_id)
    except PluginError as exc:
        raise _fail(exc) from exc
    c.audit("plugin.uninstall", "plugin", plugin_id)
    _changed(c, plugin_id)


@router.post("/{plugin_id}/run", status_code=202)
def run(plugin_id: str, body: RunIn, c: Reviewer) -> dict[str, int]:
    try:
        run_id = service(c).start(c.db, c.workspace, plugin_id, body.values, c.user.id, body.trigger, body.goal)
    except PluginError as exc:
        raise _fail(exc) from exc
    c.audit("plugin.run", "plugin", plugin_id, run=run_id)
    c.db.commit()
    return {"id": run_id}


@router.post("/{plugin_id}/actions/{action}")
def act(plugin_id: str, action: str, body: ActionIn, c: Reviewer) -> dict[str, Any]:
    c.audit("plugin.action", "plugin", plugin_id, name=action, ref=body.ref)
    c.db.commit()
    try:
        return service(c).act(c.db, c.workspace, plugin_id, action, body.ref)
    except PluginError as exc:
        raise _fail(exc) from exc


@router.get("/{plugin_id}/export")
def export(plugin_id: str, c: Viewer, type: EntityType, status: str = "approved") -> Response:
    from ..entities.rules import as_draft

    rows = c.db.scalars(
        select(Entity).filter_by(workspace_id=c.ws, entity_type=type, status=status).order_by(Entity.id).limit(20_000)
    )
    items = [as_draft(e).model_dump() | {"ai_score": e.ai_score, "status": e.status} for e in rows]
    try:
        made = service(c).export(c.db, c.workspace, plugin_id, items)
    except PluginError as exc:
        raise _fail(exc) from exc
    safe = "".join(ch for ch in made["name"] if ch.isalnum() or ch in "._-") or "export.txt"
    # Always a download, whatever type the plugin claims, so its output never runs as a page.
    headers = {"Content-Disposition": f'attachment; filename="{safe}"'}
    return Response(made["content"], media_type="application/octet-stream", headers=headers)
