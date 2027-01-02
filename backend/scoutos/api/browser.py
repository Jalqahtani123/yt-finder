from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..browser.cobrowse import MAX_POINTS, VIEWPORT
from ..browser.manager import BrowserError, BrowserManager, Viewer
from ..browser.policy import LINK_IN_BIO, PLATFORMS
from ..browser.session import NO_BROWSER
from ..core import deps
from ..core.clock import iso
from ..core.security import SESSION_COOKIE, Role
from ..db.models import BrowserSession, Creator, Entity

router = APIRouter(prefix="/api/browser", tags=["live browser"])


class StartIn(BaseModel):
    creator_id: int | None = None
    entity_id: int | None = None
    url: str = Field("", max_length=600)
    force: bool = False
    keep_open: bool = False  # stay open for questions while someone watches


class PointIn(BaseModel):
    x: float
    y: float


class AskIn(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    points: list[int] = Field([], max_length=MAX_POINTS, description="Ids from /points, in the order meant")


def manager(ctx) -> BrowserManager:
    return ctx.services["browser"]


def session_out(
    row: BrowserSession, creator: Creator | None, entity: Entity | None = None, full: bool = False
) -> dict[str, Any]:
    data = {
        "id": row.id,
        "creator": {"id": creator.id, "title": creator.title, "handle": creator.handle} if creator else None,
        "entity": {"id": entity.id, "title": entity.title, "entity_type": entity.entity_type} if entity else None,
        "status": row.status,
        "start_url": row.start_url,
        "current_url": row.current_url or row.start_url,
        "started_at": iso(row.started_at),
        "ended_at": iso(row.ended_at),
        "step_count": len(row.steps),
        "findings": row.findings,
        "error": row.error,
        "problem": "no_browser" if NO_BROWSER in row.error else None,
    }
    return data | {"steps": row.steps, "viewport": VIEWPORT} if full else data


@router.get("/sessions")
def list_sessions(c: deps.Viewer) -> dict[str, Any]:
    rows = c.db.execute(
        select(BrowserSession, Creator, Entity)
        .outerjoin(Creator, Creator.id == BrowserSession.creator_id)
        .outerjoin(Entity, Entity.id == BrowserSession.entity_id)
        .where(BrowserSession.workspace_id == c.ws)
        .order_by(BrowserSession.id.desc())
        .limit(40)
    ).all()
    extra = manager(c.ctx).policy(c.workspace).domains - PLATFORMS - LINK_IN_BIO
    return {
        "enabled": c.ctx.settings.browser_enabled,
        "cache_days": c.ctx.settings.browser_cache_days,
        "allowlist": sorted(PLATFORMS) + sorted(LINK_IN_BIO) + sorted(extra),
        "sessions": [session_out(*row) for row in rows],
    }


@router.post("/sessions", status_code=201)
def start_session(body: StartIn, c: deps.Reviewer) -> dict[str, Any]:
    creator = c.get(Creator, body.creator_id) if body.creator_id else None
    entity = c.get(Entity, body.entity_id) if body.entity_id else None
    if not creator and not entity and not body.url:
        raise HTTPException(422, "Choose something to look up, or enter an address")
    service = manager(c.ctx)
    if creator and not body.force and (hit := service.cached(c.db, creator.id)):
        return {"id": hit.id, "cached": True}
    if entity and not body.force and (hit := service.cached(c.db, entity_id=entity.id)):
        return {"id": hit.id, "cached": True}
    target = creator or entity
    kind = "creator" if creator else entity.entity_type if entity else "url"
    c.audit("browser.start", kind, target.id if target else body.url)
    c.db.commit()
    try:
        return {
            "id": service.call(service.start(c.workspace, creator, body.url.strip(), entity, keep_open=body.keep_open)),
            "cached": False,
        }
    except BrowserError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/sessions/{session_id}")
def get_session(session_id: int, c: deps.Viewer) -> dict[str, Any]:
    row = c.get(BrowserSession, session_id)
    creator = c.db.get(Creator, row.creator_id) if row.creator_id else None
    return session_out(row, creator, c.db.get(Entity, row.entity_id) if row.entity_id else None, full=True)


@router.post("/sessions/{session_id}/points")
def point_at(session_id: int, body: PointIn, c: deps.Reviewer) -> dict[str, Any] | None:
    """What is under this spot of the page. The next request can then refer to it."""
    c.get(BrowserSession, session_id)
    service = manager(c.ctx)
    try:
        return service.call(service.describe(session_id, body.x, body.y))
    except BrowserError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/sessions/{session_id}/ask", status_code=202)
def ask(session_id: int, body: AskIn, c: deps.Reviewer) -> dict[str, bool]:
    """Ask the AI to do something, usually at the spots just pointed at. The answer appears in the log."""
    c.get(BrowserSession, session_id)
    c.audit("browser.ask", "browser_session", session_id, text=body.text[:300])
    c.db.commit()
    service = manager(c.ctx)
    try:
        service.call(service.ask(session_id, body.text.strip(), body.points))
    except BrowserError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/sessions/{session_id}/{action}")
def control_session(
    session_id: int, action: Literal["pause", "resume", "take_control", "stop"], c: deps.Reviewer
) -> dict[str, bool]:
    c.get(BrowserSession, session_id)
    c.audit(f"browser.{action}", "browser_session", session_id)
    c.db.commit()
    service = manager(c.ctx)
    try:
        service.call(service.control(session_id, action))
    except BrowserError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.get("/sessions/{session_id}/snapshots/{number}.jpg")
def snapshot(session_id: int, number: int, c: deps.Viewer) -> FileResponse:
    c.get(BrowserSession, session_id)
    path = c.ctx.settings.browser_dir / str(session_id) / f"{number}.jpg"
    if not path.is_file():
        raise HTTPException(404, "That snapshot is no longer stored")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.websocket("/sessions/{session_id}/ws")
async def watch(socket: WebSocket, session_id: int) -> None:
    ctx = socket.app.state.ctx
    origin = urlsplit(socket.headers.get("origin", "")).netloc
    if origin not in {socket.headers.get("host", ""), urlsplit(ctx.settings.public_base_url).netloc}:
        return await socket.close(4403)

    def authorise() -> bool | None:
        """None = no access, else whether this person may control the page."""
        with ctx.db.session() as s:
            user = deps.user_from_cookie(ctx, s, socket.cookies.get(SESSION_COOKIE))
            row = s.get(BrowserSession, session_id)
            if not user or not row or row.workspace_id != user.workspace_id:
                return None
            return Role(user.role).rank >= Role.REVIEWER.rank

    can_control = await asyncio.to_thread(authorise)
    if can_control is None:
        return await socket.close(4401)
    await socket.accept()
    agent = manager(ctx).agents.get(session_id)
    if not agent:
        return await socket.close(4410, "This session has ended")
    viewer = Viewer()
    agent.viewers.add(viewer)
    viewer.offer(agent.state())
    viewer.offer(agent.cursor)
    if agent.last_frame:
        viewer.offer(agent.last_frame)

    async def send() -> None:
        while True:
            messages, frame = await viewer.next()
            cursor = [m for m in messages if m["type"] == "cursor"]
            for message in messages:
                if message not in cursor:
                    await socket.send_text(json.dumps(message, default=str))
            if frame:
                await socket.send_bytes(frame)
            for message in cursor:  # after the picture it belongs to
                await socket.send_text(json.dumps(message, default=str))
            if messages and agent.status in ("done", "stopped", "failed"):
                await socket.close(4410, "This session has ended")
                return

    sender = asyncio.create_task(send())
    try:
        while True:
            event = await socket.receive_json()
            if can_control and isinstance(event, dict):
                await agent.act(event)
    except (WebSocketDisconnect, ValueError, RuntimeError):
        pass
    finally:
        agent.viewers.discard(viewer)
        sender.cancel()
        with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, RuntimeError):
            await sender
