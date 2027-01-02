"""FastAPI application: API, live events and the built web app on one port."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.gzip import GZipMiddleware
from starlette.routing import Route
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__
from .api import (
    auth,
    browser,
    creators,
    dashboard,
    decisions,
    duplicates,
    entities,
    exports,
    integrations,
    leads,
    learning,
    mcp,
    oauth,
    onboarding,
    outreach,
    plugins,
    promos,
    scouting,
    search,
    system,
)
from .api import settings as settings_api
from .api import transfer as transfer_api
from .browser.manager import BrowserManager
from .config import Settings, get_settings
from .context import AppContext
from .core import recovery
from .db.migrate import pending, upgrade
from .demo.seed import seed_demo
from .discovery import fraud
from .discovery.agent import DiscoveryAgent
from .discovery.engine import ScoutEngine
from .integrations.discord_bot import DiscordBots
from .integrations.dispatch import Dispatcher
from .integrations.notify import Notifier
from .logging_setup import configure_logging
from .mcp.server import MCPGateway
from .ops import transfer
from .ops.backup import create_backup
from .ops.scheduler import Scheduler
from .ops.updates import Updates
from .outreach import sender
from .plugins.service import PluginService

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
ROUTERS = [
    module.router
    for module in (
        auth,
        onboarding,
        dashboard,
        decisions,
        duplicates,
        exports,
        creators,
        entities,
        browser,
        leads,
        learning,
        integrations,
        mcp,
        oauth,
        outreach,
        plugins,
        promos,
        scouting,
        search,
        settings_api,
        system,
        transfer_api,
    )
]

CSP = (
    "default-src 'self'; img-src 'self' data: blob: https:; style-src 'self' 'unsafe-inline'; "
    "font-src 'self' data:; connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'"
)


class _Raw:
    """Marks a function as a plain ASGI app, so the router does not treat it as a request handler."""

    def __init__(self, handler: ASGIApp) -> None:
        self.handler = handler

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.handler(scope, receive, send)


class _CompressAssets:
    """Scripts and styles shrink to about a third. Answers with data in them are left alone."""

    def __init__(self, app: ASGIApp) -> None:
        self.app, self.compressed = app, GZipMiddleware(app, minimum_size=1000, compresslevel=6)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        asset = scope["type"] == "http" and scope["path"].startswith("/assets/")
        await (self.compressed if asset else self.app)(scope, receive, send)


def create_app(settings: Settings | None = None, ctx: AppContext | None = None) -> FastAPI:
    settings = settings or (ctx.settings if ctx else get_settings())
    configure_logging(settings.log_level, settings.log_file)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # An import is put in place here, before the database is opened.
        imported = None if ctx else transfer.finish(settings)
        context = ctx or AppContext.build(settings)
        context.services.setdefault("last_import", imported)
        if pending(context.db):  # no copy, no change: an update must never be able to lose data
            log.info("This version changes the database, so a backup is made first")
            create_backup(context)
        upgrade(context.db)
        recovery.expire(context)
        if settings.seed_demo_data:
            with context.db.session() as s:
                seed_demo(s, context.crypto)
        context.engine = ScoutEngine(context)
        app.state.ctx = context
        browsers = context.services["browser"] = BrowserManager(context)
        browsers.recover()
        fraud.listen(context)
        plugin_service = context.services["plugins"] = PluginService(context, context.plugin_web)
        plugin_service.recover()
        agent = context.services["agent"] = DiscoveryAgent(context)
        context.services["updates"] = Updates(context)
        gateway = context.services["mcp"] = MCPGateway(context)
        dispatcher = context.services["dispatcher"] = Dispatcher()
        notifier = context.services["notifier"] = Notifier(context, dispatcher)
        if settings.discord_bot_enabled and settings.dry_run:
            log.warning("The Discord bot stays offline while DRY_RUN is on")
        elif settings.discord_bot_enabled:
            notifier.bot = DiscordBots(context)
            await notifier.bot.start()
        sender.recover(context)
        scheduler = None
        if settings.scheduler_enabled:
            scheduler = context.services["scheduler"] = Scheduler(context)
            scheduler.start()
        context.engine.start_thread()
        log.info("ScoutOS %s ready (dry run %s)", __version__, "on" if settings.dry_run else "OFF")
        try:
            async with gateway.running():
                yield
        finally:
            await asyncio.to_thread(agent.shutdown)
            await asyncio.to_thread(plugin_service.shutdown)
            await browsers.shutdown()
            if scheduler:
                await asyncio.to_thread(scheduler.stop)
            if notifier.bot:
                await notifier.bot.stop()
            context.engine.shutdown()
            dispatcher.stop()
            context.close()  # truncates the WAL so the database is a single clean file

    app = FastAPI(
        title="ScoutOS",
        version=__version__,
        description="Self-hosted discovery of creators, places, businesses and more, with review and outreach.",
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # Cookies are SameSite=Lax; this also refuses state changes sent from another site's page.
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and request.url.path.startswith("/api/"):
            allowed = {request.headers.get("host", ""), urlsplit(settings.public_base_url).netloc}
            if urlsplit(origin).netloc not in allowed and not request.url.path.startswith("/api/telemetry/"):
                return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if not request.url.path.startswith(("/docs", "/redoc", "/openapi")):
            response.headers.setdefault("Content-Security-Policy", CSP)
        return response

    if not settings.desktop:  # there the page comes from the same computer
        app.add_middleware(_CompressAssets)

    @app.exception_handler(RequestValidationError)
    async def readable_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        """One sentence the UI can show, and never an echo of submitted values."""
        first = exc.errors()[0]
        name = str(first["loc"][-1]).replace("_", " ")
        return JSONResponse(
            {"detail": f"{name}: {first['msg']}", "errors": [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]},
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse({"detail": "Something went wrong on the server. Check its log."}, status_code=500)

    for router in ROUTERS:
        app.include_router(router)

    async def mcp_endpoint(scope: Scope, receive: Receive, send: Send) -> None:
        await scope["app"].state.ctx.services["mcp"](scope, receive, send)

    app.router.routes.append(Route("/mcp", _Raw(mcp_endpoint), methods=["GET", "POST", "DELETE"]))

    @app.get("/{path:path}", include_in_schema=False)
    def web_app(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        target = (STATIC / path).resolve()
        if path and target.is_relative_to(STATIC.resolve()) and target.is_file():
            immutable = path.startswith("assets/")
            cache = "public, max-age=31536000, immutable" if immutable else "no-cache"
            return FileResponse(target, headers={"Cache-Control": cache})
        index = STATIC / "index.html"
        if index.is_file():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return JSONResponse({"detail": "The web app is not built. Run `make build`."}, status_code=503)

    return app
