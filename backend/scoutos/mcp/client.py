"""Use tools from other MCP servers over Streamable HTTP.

Only HTTP servers are supported. The other transport starts a program on this machine, and ScoutOS never runs commands
that arrive through its web interface.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Coroutine
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..context import AppContext
from ..core.clock import iso, utcnow
from ..core.crypto import DecryptionError, mask
from ..db.models import MCPServer

TIMEOUT = 45.0
MAX_TOOLS = 100
MAX_TEXT = 60_000


class MCPClientError(RuntimeError):
    """The other server refused or failed. The message is safe to show."""


def headers_of(ctx: AppContext, row: MCPServer) -> dict[str, str]:
    try:
        saved = ctx.crypto.decrypt_json(row.secrets_enc)
    except DecryptionError as exc:
        raise MCPClientError(f"{exc} Enter the token for {row.name} again.") from exc
    if not saved.get("token"):
        return {}
    header = saved.get("header") or "Authorization"
    plain = saved["token"] if header.lower() != "authorization" or " " in saved["token"] else f"Bearer {saved['token']}"
    return {header: plain}


def _reason(exc: BaseException) -> str:
    while isinstance(exc, BaseExceptionGroup) and exc.exceptions:
        exc = exc.exceptions[0]
    if isinstance(exc, httpx2.HTTPStatusError):
        return f"it returned an error ({exc.response.status_code})"
    if isinstance(exc, TimeoutError | httpx2.TimeoutException):
        return "it took too long to answer"
    if isinstance(exc, httpx2.RequestError):
        return f"it could not be reached ({type(exc).__name__})"
    if isinstance(exc, MCPClientError):
        return str(exc)
    if isinstance(exc, MCPError):
        return exc.message[:200]
    return type(exc).__name__


def _run[T](name: str, work: Coroutine[Any, Any, T]) -> T:
    """Callers are on worker threads, so each call gets its own short-lived loop."""

    async def bounded() -> T:
        async with asyncio.timeout(TIMEOUT):
            return await work

    try:
        return asyncio.run(bounded())
    except (Exception, BaseExceptionGroup) as exc:
        raise MCPClientError(f"{name}: {_reason(exc)}") from exc


async def _with_client(url: str, headers: dict[str, str], use: Any) -> Any:
    refused: list[int] = []

    async def note(response: httpx2.Response) -> None:  # the SDK reports every refusal in the same words
        if response.status_code in (401, 403):
            refused.append(response.status_code)

    hooks: Any = {"response": [note]}
    agent = {"User-Agent": f"ScoutOS/{__version__}"}
    try:
        async with (
            httpx2.AsyncClient(headers={**agent, **headers}, timeout=TIMEOUT, event_hooks=hooks) as http,
            Client(streamable_http_client(url, http_client=http), read_timeout_seconds=TIMEOUT) as client,
        ):
            return await use(client)
    except (Exception, BaseExceptionGroup) as exc:
        if refused:
            raise MCPClientError("it refused the token") from exc
        raise


def _tool(t: Any) -> dict[str, Any]:
    notes = t.annotations
    return {
        "name": t.name,
        "title": (t.title or t.name)[:120],
        "description": (t.description or "")[:1000],
        "input_schema": t.input_schema,
        "read_only": bool(notes and notes.read_only_hint),
    }


def fetch_tools(ctx: AppContext, row: MCPServer) -> list[dict[str, Any]]:
    async def use(client: Client) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor = None
        while len(tools) < MAX_TOOLS:
            page = await client.list_tools(cursor=cursor)
            tools += [_tool(t) for t in page.tools]
            cursor = page.next_cursor
            if not cursor:
                break
        return tools[:MAX_TOOLS]

    return _run(row.name, _with_client(row.url, headers_of(ctx, row), use))


def test(ctx: AppContext, s: Session, row: MCPServer) -> dict[str, Any]:
    """Connect, refresh the tool list, and switch on newly seen tools only if they say they are read-only."""
    began = time.monotonic()
    known = {t["name"] for t in row.tools}
    s.expunge(row)
    s.rollback()  # hold nothing open during the call
    try:
        tools = fetch_tools(ctx, row)
        ok, message = True, f"Connected. {len(tools)} tool{'' if len(tools) == 1 else 's'}"
    except MCPClientError as exc:
        tools, ok, message = None, False, str(exc)
    row = s.get_one(MCPServer, row.id)
    if tools is not None:
        names = {t["name"] for t in tools}
        kept = [n for n in row.allowed_tools if n in names]
        row.allowed_tools = kept + [t["name"] for t in tools if t["read_only"] and t["name"] not in known]
        row.tools = tools
    row.status, row.status_message, row.last_checked_at = "connected" if ok else "error", message, utcnow()
    row.latency_ms = round((time.monotonic() - began) * 1000)
    return {"ok": ok, "message": message, "latency_ms": row.latency_ms}


def call_tool(ctx: AppContext, row: MCPServer, name: str, arguments: dict[str, Any], simulate: bool) -> str:
    """The tool's answer as text. During a dry run only tools marked read-only are called."""
    tool = next((t for t in row.tools if t["name"] == name), None)
    if not row.enabled or not tool or name not in row.allowed_tools:
        raise MCPClientError(f"{name} is not switched on for {row.name}")
    if simulate and not tool["read_only"]:
        raise MCPClientError(f"Dry run: {name} was not called, because it is not marked read-only")

    async def use(client: Client) -> str:
        result = await client.call_tool(name, arguments)
        if result.structured_content is not None:
            text = json.dumps(result.structured_content, ensure_ascii=False)
        else:
            text = "\n".join(getattr(part, "text", "") for part in result.content)
        if result.is_error:
            raise MCPClientError(text[:300] or "the tool reported an error")
        return text[:MAX_TEXT]

    return _run(row.name, _with_client(row.url, headers_of(ctx, row), use))


def usable(s: Session, workspace_id: int, simulate: bool) -> list[tuple[MCPServer, dict[str, Any]]]:
    """Every tool the discovery agent may call now."""
    rows = s.scalars(select(MCPServer).filter_by(workspace_id=workspace_id, enabled=True).order_by(MCPServer.id))
    return [
        (row, tool)
        for row in rows
        for tool in row.tools
        if tool["name"] in row.allowed_tools and (tool["read_only"] or not simulate)
    ]


def server_out(ctx: AppContext, row: MCPServer) -> dict[str, Any]:
    try:
        saved = ctx.crypto.decrypt_json(row.secrets_enc)
    except DecryptionError:
        saved = {}
    fields = ("id", "name", "url", "enabled", "allowed_tools", "status", "status_message", "latency_ms")
    return {f: getattr(row, f) for f in fields} | {
        "header": saved.get("header") or "Authorization",
        "token": mask(saved.get("token")),
        "tools": [{k: t[k] for k in ("name", "title", "description", "read_only")} for t in row.tools],
        "last_checked_at": iso(row.last_checked_at),
    }
