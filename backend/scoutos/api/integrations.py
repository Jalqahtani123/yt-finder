from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..core.crypto import DecryptionError
from ..core.deps import Admin, Current, Viewer
from ..core.events import emit
from ..integrations.registry import AI_PROVIDERS, BY_ID, EMAIL_PROVIDERS
from ..integrations.testers import run_test
from ..llm.base import LLMError
from ..llm.providers import build_provider

router = APIRouter(prefix="/api/integrations", tags=["integrations"])


class SaveIn(BaseModel):
    values: dict[str, str | int | float | None] = Field(default_factory=dict)
    activate: bool = True


class ToggleIn(BaseModel):
    enabled: bool


def _spec(provider: str):
    if provider not in BY_ID:
        raise HTTPException(404, "Unknown integration")
    return BY_ID[provider]


def _item(c: Current, provider: str) -> dict[str, Any]:
    return next(i for i in c.ctx.store.catalog(c.db, c.workspace) if i["id"] == provider)


def _credentials(c: Current, provider: str) -> dict[str, Any]:
    try:
        credentials = c.ctx.store.credentials(c.db, c.ws, provider)
    except DecryptionError as exc:
        raise HTTPException(409, f"{exc} Enter them again.") from exc
    if not credentials:
        raise HTTPException(409, "Save this integration first")
    return credentials


@router.get("")
def catalog(c: Viewer) -> list[dict[str, Any]]:
    return c.ctx.store.catalog(c.db, c.workspace)


@router.put("/{provider}")
def save(provider: str, body: SaveIn, c: Admin) -> dict[str, Any]:
    _spec(provider)
    values = {k: str(v) for k, v in body.values.items() if v is not None}
    try:
        c.ctx.store.save(c.db, c.ws, provider, values)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.activate and provider in AI_PROVIDERS:
        c.workspace.settings = {**c.workspace.settings, "llm_provider": provider}
    if body.activate and provider in EMAIL_PROVIDERS:
        c.workspace.settings = {**c.workspace.settings, "email_provider": provider}
    c.audit("integration.save", "integration", provider, fields=sorted(values))
    c.db.commit()
    return _item(c, provider)


@router.post("/{provider}/test")
def test_connection(provider: str, c: Admin) -> dict[str, Any]:
    _spec(provider)
    credentials = _credentials(c, provider)
    c.db.rollback()  # release the connection's snapshot before the network call
    ok, message, latency = run_test(c.ctx, c.workspace, provider, credentials)
    c.ctx.store.mark(c.db, c.ws, provider, ok, message, latency)
    c.audit("integration.test", "integration", provider, ok=ok)
    emit(c.db, c.ws, "integrations", {"provider": provider, "ok": ok})
    c.db.commit()
    return {"ok": ok, "message": message, "latency_ms": latency}


@router.get("/{provider}/models")
def models(provider: str, c: Admin) -> list[str]:
    if provider not in AI_PROVIDERS:
        raise HTTPException(404, "Not an AI provider")
    credentials = _credentials(c, provider)
    client = build_provider(provider, credentials, c.ctx.http, 30)
    try:
        return client.list_models() if client else []
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/{provider}/activate")
def activate(provider: str, c: Admin) -> dict[str, Any]:
    _spec(provider)
    _credentials(c, provider)
    key = "llm_provider" if provider in AI_PROVIDERS else "email_provider" if provider in EMAIL_PROVIDERS else None
    if not key:
        raise HTTPException(422, "Only AI and email integrations have an active choice")
    c.workspace.settings = {**c.workspace.settings, key: provider}
    c.audit("integration.activate", "integration", provider)
    c.db.commit()
    return _item(c, provider)


@router.patch("/{provider}")
def toggle(provider: str, body: ToggleIn, c: Admin) -> dict[str, Any]:
    row = c.ctx.store.row(c.db, c.ws, provider)
    if not row:
        raise HTTPException(404, "Not configured")
    row.enabled = body.enabled
    c.audit("integration.toggle", "integration", provider, enabled=body.enabled)
    c.db.commit()
    return _item(c, provider)


@router.delete("/{provider}", status_code=204)
def remove(provider: str, c: Admin) -> None:
    row = c.ctx.store.row(c.db, c.ws, provider)
    if row:
        c.db.delete(row)
        c.audit("integration.remove", "integration", provider)
        c.db.commit()
