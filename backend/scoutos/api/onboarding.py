from __future__ import annotations

import secrets
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..core.activity import audit, record
from ..core.deps import AdminUser, AnyUser, Ctx, Db, user_from_cookie
from ..core.security import SESSION_COOKIE, Role
from ..db.models import User, Workspace
from ..demo.seed import seed_demo
from ..presets.loader import add_queries, create_workspace, load_presets
from .auth import create_first_admin, has_users, user_out

router = APIRouter(prefix="/api", tags=["workspaces"])
PresetId = Literal["gaming", "indie_games", "saas", "ecommerce", "custom"]


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    preset: PresetId = "custom"
    focus: list[str] = Field(default_factory=list)
    niche_description: str = Field("", max_length=4000)
    product_name: str = Field("", max_length=160)
    product_url: str = Field("", max_length=400)
    product_pitch: str = Field("", max_length=2000)
    sender_name: str = Field("", max_length=120)
    keywords: list[str] = Field(default_factory=list, max_length=60)
    target_languages: list[str] = Field(default_factory=list, max_length=10)
    target_regions: list[str] = Field(default_factory=list, max_length=20)
    kpi_label: str = Field("", max_length=60)


class WorkspacePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    niche_description: str | None = Field(None, max_length=4000)
    product_name: str | None = Field(None, max_length=160)
    product_url: str | None = Field(None, max_length=400)
    product_pitch: str | None = Field(None, max_length=2000)
    sender_name: str | None = Field(None, max_length=120)
    keywords: list[str] | None = Field(None, max_length=60)
    exclude_keywords: list[str] | None = Field(None, max_length=100)
    target_languages: list[str] | None = Field(None, max_length=10)
    target_regions: list[str] | None = Field(None, max_length=20)
    min_subscribers: int | None = Field(None, ge=0)
    max_subscribers: int | None = Field(None, ge=1)
    min_avg_views: int | None = Field(None, ge=0)
    kpi_label: str | None = Field(None, min_length=1, max_length=60)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")
    onboarded: bool | None = None


class DemoIn(BaseModel):
    preset: PresetId = "indie_games"


def workspace_out(w: Workspace) -> dict[str, Any]:
    preset = load_presets()[w.preset]
    fields = (
        "id",
        "name",
        "preset",
        "niche_description",
        "product_name",
        "product_url",
        "product_pitch",
        "sender_name",
        "keywords",
        "exclude_keywords",
        "target_languages",
        "target_regions",
        "min_subscribers",
        "max_subscribers",
        "min_avg_views",
        "kpi_label",
        "currency",
        "is_demo",
        "onboarded",
    )
    return {f: getattr(w, f) for f in fields} | {"events": preset.events, "tracking_hint": preset.tracking_hint}


def normalise(values: dict[str, Any]) -> dict[str, Any]:
    if values.get("target_languages") is not None:
        values["target_languages"] = [v.strip().lower()[:2] for v in values["target_languages"] if v.strip()]
    if values.get("target_regions") is not None:
        values["target_regions"] = [v.strip().upper()[:2] for v in values["target_regions"] if v.strip()]
    return values


def new_telemetry_token(ctx, workspace: Workspace) -> str:
    token = secrets.token_urlsafe(24)
    workspace.telemetry_token_enc = ctx.crypto.encrypt(token)
    workspace.telemetry_token_hash = ctx.crypto.digest(token)
    return token


@router.get("/presets")
def presets() -> list[dict[str, Any]]:
    return [p.model_dump(exclude={"templates"}) for p in load_presets().values()]


@router.get("/workspaces")
def list_workspaces(db: Db, user: AnyUser) -> dict[str, Any]:
    rows = db.scalars(select(Workspace).order_by(Workspace.id)).all()
    return {"current_id": user.workspace_id, "items": [workspace_out(w) for w in rows]}


@router.post("/workspaces", status_code=201)
def add_workspace(body: WorkspaceIn, ctx: Ctx, db: Db, user: AdminUser) -> dict[str, Any]:
    values = normalise(body.model_dump(exclude={"name", "preset", "focus"}))
    workspace = create_workspace(db, name=body.name, preset_id=body.preset, focus=body.focus, **values)
    new_telemetry_token(ctx, workspace)
    user.workspace_id = workspace.id
    record(db, workspace.id, "engine", f"Workspace \u201c{workspace.name}\u201d is ready")
    audit(db, user, "workspace.create", "workspace", workspace.id, preset=body.preset)
    db.commit()
    return workspace_out(workspace)


@router.patch("/workspaces/{workspace_id}")
def patch_workspace(workspace_id: int, body: WorkspacePatch, db: Db, user: AdminUser) -> dict[str, Any]:
    workspace = db.get(Workspace, workspace_id)
    if not workspace:
        raise HTTPException(404, "Not found")
    values = normalise(body.model_dump(exclude_none=True))
    low = values.get("min_subscribers", workspace.min_subscribers)
    if low >= values.get("max_subscribers", workspace.max_subscribers):
        raise HTTPException(422, "The minimum subscriber count must be below the maximum")
    for key, value in values.items():
        setattr(workspace, key, value)
    if values.get("keywords"):
        add_queries(db, workspace, values["keywords"], "manual")
    audit(db, user, "workspace.update", "workspace", workspace.id, fields=sorted(values))
    db.commit()
    return workspace_out(workspace)


@router.post("/workspaces/{workspace_id}/switch")
def switch_workspace(workspace_id: int, db: Db, user: AnyUser) -> dict[str, Any]:
    workspace = db.get(Workspace, workspace_id)
    if not workspace:
        raise HTTPException(404, "Not found")
    user.workspace_id = workspace.id
    db.commit()
    return workspace_out(workspace)


@router.delete("/workspaces/{workspace_id}", status_code=204)
def delete_workspace(workspace_id: int, ctx: Ctx, db: Db, user: AdminUser) -> None:
    workspace = db.get(Workspace, workspace_id)
    if not workspace:
        raise HTTPException(404, "Not found")
    if ctx.engine:
        ctx.engine.pause(workspace)
    fallback = db.scalar(select(Workspace.id).where(Workspace.id != workspace_id).order_by(Workspace.id))
    for member in db.scalars(select(User).where(User.workspace_id == workspace_id)):
        member.workspace_id = fallback
    db.flush()
    audit(db, user, "workspace.delete", "workspace", workspace_id, name=workspace.name)
    db.delete(workspace)
    db.commit()


@router.post("/onboarding/demo", status_code=201)
def try_demo(body: DemoIn, request: Request, response: Response, ctx: Ctx, db: Db) -> dict[str, Any]:
    """One click from a fresh container to a full app. Creates the owner account if there is none."""
    password = None
    user = user_from_cookie(ctx, db, request.cookies.get(SESSION_COOKIE))
    if user is None:
        if has_users(db):
            raise HTTPException(401, "Sign in to open the demo")
        password = secrets.token_urlsafe(12)
        user = create_first_admin(ctx, db, response, "demo", password)
    elif user.role != Role.ADMIN:
        raise HTTPException(403, "This needs the ADMIN role")
    workspace = seed_demo(db, ctx.crypto, body.preset)
    user.workspace_id = workspace.id
    db.commit()
    return {"user": user_out(user), "workspace": workspace_out(workspace), "generated_password": password}
