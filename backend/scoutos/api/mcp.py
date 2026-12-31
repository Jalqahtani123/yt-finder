"""Access tokens for outside AI agents, external MCP servers, and searching in plain words."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..core.clock import iso
from ..core.deps import Admin, Reviewer, Viewer
from ..core.events import emit
from ..db.models import MCPServer, MCPToken
from ..entities.schemas import web_url
from ..mcp import client
from ..mcp.server import Caller, new_token
from ..plugins.service import PluginError

router = APIRouter(prefix="/api", tags=["AI agents (MCP)"])


class TokenIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    can_run: bool = True
    can_act: bool = False


class ServerIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    url: str = Field(min_length=8, max_length=400)
    header: str = Field("Authorization", pattern=r"^[A-Za-z][A-Za-z0-9-]{0,60}$")
    token: str = Field("", max_length=4000)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        if not (clean := web_url(value)):
            raise ValueError("Enter an http or https address")
        return clean


class ServerPatch(BaseModel):
    enabled: bool | None = None
    allowed_tools: list[str] | None = Field(None, max_length=200)


class GoalIn(BaseModel):
    goal: str = Field(min_length=3, max_length=500)


def _token(row: MCPToken) -> dict[str, Any]:
    fields = ("id", "name", "hint", "can_run", "can_act")
    return {f: getattr(row, f) for f in fields} | {
        "last_used_at": iso(row.last_used_at),
        "created_at": iso(row.created_at),
    }


@router.get("/mcp")
def overview(c: Admin) -> dict[str, Any]:
    tokens = c.db.scalars(select(MCPToken).filter_by(workspace_id=c.ws).order_by(MCPToken.id.desc()))
    servers = c.db.scalars(select(MCPServer).filter_by(workspace_id=c.ws).order_by(MCPServer.id))
    everything = Caller(0, "", c.workspace, True, True)
    offers = c.ctx.services["mcp"].offers(everything).values()
    return {
        "url": f"{c.ctx.settings.public_base_url}/mcp",
        "tokens": [_token(t) for t in tokens],
        "servers": [client.server_out(c.ctx, r) for r in servers],
        "tools": [{"name": o.tool.name, "title": o.tool.title, "description": o.tool.description} for o in offers],
        "dry_run": c.ctx.settings.dry_run or c.workspace.is_demo,
    }


@router.post("/mcp/tokens", status_code=201)
def create_token(body: TokenIn, c: Admin) -> dict[str, Any]:
    """The token is in this answer and never again."""
    token, digest = new_token(c.ctx)
    row = MCPToken(workspace_id=c.ws, token_hash=digest, hint=token[-4:], created_by=c.user.id, **body.model_dump())
    c.db.add(row)
    c.db.flush()
    c.audit("mcp.token_create", "mcp_token", row.id, name=row.name, can_run=row.can_run, can_act=row.can_act)
    c.db.commit()
    return _token(row) | {"token": token}


@router.delete("/mcp/tokens/{token_id}", status_code=204)
def revoke_token(token_id: int, c: Admin) -> None:
    row = c.get(MCPToken, token_id)
    c.audit("mcp.token_revoke", "mcp_token", row.id, name=row.name)
    c.db.delete(row)
    c.db.commit()


def _save(c: Admin, row: MCPServer, body: ServerIn) -> dict[str, Any]:
    taken = c.db.scalar(select(MCPServer.id).filter_by(workspace_id=c.ws, name=body.name.strip()))
    if taken and taken != row.id:
        raise HTTPException(409, "Another server already has that name")
    saved = c.ctx.crypto.decrypt_json(row.secrets_enc) if row.secrets_enc and row.url == body.url else {}
    # Moving to another address drops the old token, so it is never sent to a new host.
    token = body.token.strip() or saved.get("token", "")
    row.name, row.url = body.name.strip(), body.url
    row.secrets_enc = c.ctx.crypto.encrypt_json({"header": body.header, "token": token})
    row.status, row.status_message = "untested", ""
    c.db.add(row)
    c.db.flush()
    c.audit("mcp.server_save", "mcp_server", row.id, name=row.name, url=row.url)
    c.db.commit()
    return client.server_out(c.ctx, row)


@router.post("/mcp/servers", status_code=201)
def add_server(body: ServerIn, c: Admin) -> dict[str, Any]:
    return _save(c, MCPServer(workspace_id=c.ws, name="", url="", tools=[], allowed_tools=[]), body)


@router.put("/mcp/servers/{server_id}")
def edit_server(server_id: int, body: ServerIn, c: Admin) -> dict[str, Any]:
    return _save(c, c.get(MCPServer, server_id), body)


@router.patch("/mcp/servers/{server_id}")
def patch_server(server_id: int, body: ServerPatch, c: Admin) -> dict[str, Any]:
    row = c.get(MCPServer, server_id)
    if body.enabled is not None:
        row.enabled = body.enabled
    if body.allowed_tools is not None:
        names = {t["name"] for t in row.tools}
        row.allowed_tools = [n for n in dict.fromkeys(body.allowed_tools) if n in names]
    c.audit("mcp.server_update", "mcp_server", row.id, **body.model_dump(exclude_none=True))
    c.db.commit()
    return client.server_out(c.ctx, row)


@router.post("/mcp/servers/{server_id}/test")
def test_server(server_id: int, c: Admin) -> dict[str, Any]:
    result = client.test(c.ctx, c.db, c.get(MCPServer, server_id))
    c.audit("mcp.server_test", "mcp_server", server_id, ok=result["ok"])
    emit(c.db, c.ws, "integrations", {})
    c.db.commit()
    return result


@router.delete("/mcp/servers/{server_id}", status_code=204)
def remove_server(server_id: int, c: Admin) -> None:
    row = c.get(MCPServer, server_id)
    c.audit("mcp.server_remove", "mcp_server", row.id, name=row.name)
    c.db.delete(row)
    c.db.commit()


@router.get("/discover")
def discovery_state(c: Viewer) -> dict[str, Any]:
    """Whether plain-word search is possible, and which tools it would choose from."""
    agent = c.ctx.services["agent"]
    names = [o.plugin_id or f"{o.server.name}: {o.tool}" for o in agent.options(c.db, c.workspace)]
    return {"ready": c.ctx.llm(c.workspace) is not None and bool(names), "ai": c.ctx.llm(c.workspace) is not None, "tools": names}  # fmt: skip


@router.post("/discover", status_code=202)
def discover(body: GoalIn, c: Reviewer) -> dict[str, int]:
    """Describe what to find. The AI picks finders, runs them and queues what they return."""
    try:
        run_id = c.ctx.services["agent"].start(c.db, c.workspace, body.goal.strip(), c.user.id)
    except PluginError as exc:
        raise HTTPException(409, str(exc)) from exc
    c.audit("discover.start", "run", run_id, goal=body.goal)
    c.db.commit()
    return {"id": run_id}
