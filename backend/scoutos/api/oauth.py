from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException
from fastapi.responses import RedirectResponse

from ..core.deps import Admin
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


@router.get("/callback/{provider}", include_in_schema=False)
def callback(provider: str, c: Admin, code: str = "", state: str = "", error: str = "") -> RedirectResponse:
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
    return RedirectResponse(f"/integrations?{urlencode(result)}", status_code=303)
