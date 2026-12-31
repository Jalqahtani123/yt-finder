"""Workspace profile, feature switches, platforms and alerts."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..core.clock import iso
from ..core.deps import Admin, Viewer
from ..db.models import SystemState
from ..discovery.connectors import CONNECTORS, state_key
from ..discovery.pipeline import DEFAULT_MIN_QUEUE_SCORE
from ..integrations.notify import alert_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])
PROFILE = (
    "name", "niche_description", "product_name", "product_url", "product_pitch", "sender_name", "exclude_keywords",
    "target_languages", "target_regions", "min_subscribers", "max_subscribers", "min_avg_views", "kpi_label",
    "currency",
)  # fmt: skip


class ProfileIn(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    niche_description: str | None = Field(None, max_length=2000)
    product_name: str | None = Field(None, max_length=160)
    product_url: str | None = Field(None, max_length=400, pattern=r"^(https?://\S+)?$")
    product_pitch: str | None = Field(None, max_length=2000)
    sender_name: str | None = Field(None, max_length=120)
    exclude_keywords: list[str] | None = Field(None, max_length=60)
    target_languages: list[str] | None = Field(None, max_length=20)
    target_regions: list[str] | None = Field(None, max_length=50)
    min_subscribers: int | None = Field(None, ge=0)
    max_subscribers: int | None = Field(None, ge=1)
    min_avg_views: int | None = Field(None, ge=0)
    kpi_label: str | None = Field(None, max_length=60)
    currency: str | None = Field(None, pattern=r"^[A-Z]{3}$")


class AlertsIn(BaseModel):
    creators: bool | None = None
    quota: bool | None = None
    digest: bool | None = None
    promo: bool | None = None
    replies: bool | None = None
    threshold: int | None = Field(None, ge=0, le=100)


class SettingsIn(BaseModel):
    profile: ProfileIn | None = None
    alerts: AlertsIn | None = None
    connectors: dict[str, bool] | None = None
    min_queue_score: int | None = Field(None, ge=0, le=100)
    vision_scoring_enabled: bool | None = None
    outreach_enabled: bool | None = None


def _out(c: Viewer) -> dict[str, Any]:
    w, ctx = c.workspace, c.ctx
    connectors = []
    for name, cls in CONNECTORS.items():
        row = ctx.store.row(c.db, w.id, name)
        last = c.db.get(SystemState, state_key(w.id, name))
        connectors.append(
            {
                "id": name,
                "name": cls.name,
                "connected": bool(row and row.enabled),
                "enabled": bool(w.settings.get("connectors", {}).get(name)),
                "last_run_at": iso(last.updated_at) if last else None,
            }
        )
    return {
        "profile": {f: getattr(w, f) for f in PROFILE},
        "alerts": alert_settings(ctx, w),
        "connectors": connectors,
        "min_queue_score": w.settings.get("min_queue_score", DEFAULT_MIN_QUEUE_SCORE),
        "vision_scoring_enabled": ctx.flag(w, "vision_scoring_enabled"),
        "outreach_enabled": ctx.flag(w, "outreach_enabled"),
        "environment": {
            "dry_run": ctx.settings.dry_run,
            "discord_bot_enabled": ctx.settings.discord_bot_enabled,
            "browser_enabled": ctx.settings.browser_enabled,
            "public_base_url": ctx.settings.public_base_url,
        },
    }


@router.get("")
def read(c: Viewer) -> dict[str, Any]:
    return _out(c)


@router.patch("")
def write(body: SettingsIn, c: Admin) -> dict[str, Any]:
    w, settings = c.workspace, dict(c.workspace.settings)
    if body.profile:
        for key, value in body.profile.model_dump(exclude_none=True).items():
            setattr(w, key, value)
        if w.min_subscribers > w.max_subscribers:
            raise HTTPException(422, "The smallest channel size is above the largest")
    if body.alerts:
        settings["alerts"] = {**settings.get("alerts", {}), **body.alerts.model_dump(exclude_none=True)}
    if body.connectors is not None:
        for name, on in body.connectors.items():
            if name not in CONNECTORS:
                raise HTTPException(404, "Unknown platform")
            if on and not c.ctx.store.credentials(c.db, c.ws, name):
                raise HTTPException(409, f"Connect {CONNECTORS[name].name} in Integrations first")
        settings["connectors"] = {**settings.get("connectors", {}), **body.connectors}
    for key in ("min_queue_score", "vision_scoring_enabled", "outreach_enabled"):
        if (value := getattr(body, key)) is not None:
            settings[key] = value
    w.settings = settings
    c.audit("settings.update", "workspace", w.id, fields=sorted(body.model_dump(exclude_none=True)))
    c.db.commit()
    return _out(c)
