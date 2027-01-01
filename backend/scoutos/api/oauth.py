from __future__ import annotations

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from ..core.deps import Admin, Ctx, Current, Db, require, user_from_cookie
from ..core.security import SESSION_COOKIE, Role
from ..db.models import User
from ..integrations import oauth

router = APIRouter(prefix="/api/oauth", tags=["integrations"])


@router.post("/{provider}/start")
def start(provider: str, c: Admin) -> dict[str, str]:
    if provider not in oauth.ENDPOINTS:
        raise HTTPException(404, "This integration does not use sign-in")
    credentials = c.ctx.store.credentials(c.db, c.ws, provider)
    if not credentials:
        raise HTTPException(409, "Save the client ID and secret first")
    try:
        return {"url": oauth.authorize_url(c.ctx, c.ws, c.user.id, provider, credentials)}
    except oauth.OAuthError as exc:
        raise HTTPException(422, str(exc)) from exc


def _returning(request: Request, ctx: Ctx, db: Db, state: str = "") -> Current:
    """The admin coming back from the sign-in page.

    The desktop app opens that page in the person's own browser, which has no ScoutOS cookie. There the state says who
    it is: only this server can have written it, for an admin who was signed in less than ten minutes ago.
    """
    user = user_from_cookie(ctx, db, request.cookies.get(SESSION_COOKIE))
    if not user and ctx.settings.desktop and (starter := oauth.starter(ctx, state)):
        user = db.get(User, starter)
    if not user or not user.is_active:
        raise HTTPException(401, "Sign in to continue")
    return require(Role.ADMIN)(request, ctx, db, user)


_DONE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>ScoutOS</title>
<style>body{font:17px/1.5 system-ui,sans-serif;display:grid;place-content:center;min-height:90vh;text-align:center}</style>
<h1>%s</h1><p>You can close this page and go back to ScoutOS.</p>"""


@router.get("/callback/{provider}", include_in_schema=False)
def callback(
    provider: str,
    request: Request,
    c: Annotated[Current, Depends(_returning)],
    code: str = "",
    state: str = "",
    error: str = "",
) -> Response:
    result = {"provider": provider}
    try:
        if provider not in oauth.ENDPOINTS or error or not code:
            raise oauth.OAuthError("The sign-in was cancelled")
        parsed = oauth.read_state(c.ctx, state, c.user.id, provider)
        c.db.rollback()
        oauth.finish(c.ctx, parsed, code)
        c.audit("integration.sign_in", "integration", provider)
        c.db.commit()
    except oauth.OAuthError as exc:
        result["error"] = str(exc)
    if not request.cookies.get(SESSION_COOKIE):
        return HTMLResponse(_DONE % ("That did not work" if "error" in result else "You are signed in"))
    return RedirectResponse(f"/integrations?{urlencode(result)}", status_code=303)
