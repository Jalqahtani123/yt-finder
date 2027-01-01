"""OAuth 2.0 sign-in for Google and Microsoft, and access tokens that refresh themselves."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from ..context import AppContext
from ..core.crypto import DecryptionError

STATE_TTL = 600


class OAuthError(RuntimeError):
    """Safe to show."""


@dataclass(frozen=True)
class Endpoint:
    authorize: str
    token: str
    scopes: tuple[str, ...]
    profile: str
    extra: tuple[tuple[str, str], ...] = ()


_GOOGLE = ("https://accounts.google.com/o/oauth2/v2/auth", "https://oauth2.googleapis.com/token")
_GOOGLE_EXTRA = (("access_type", "offline"), ("prompt", "consent"))
_GOOGLE_PROFILE = "https://openidconnect.googleapis.com/v1/userinfo"
_LOGIN = "https://login.microsoftonline.com/{tenant}/oauth2/v2.0"

ENDPOINTS = {
    "gmail": Endpoint(
        *_GOOGLE,
        (
            "openid",
            "email",
            "https://www.googleapis.com/auth/gmail.send",
            "https://www.googleapis.com/auth/gmail.readonly",
        ),
        _GOOGLE_PROFILE,
        _GOOGLE_EXTRA,
    ),
    "google_sheets": Endpoint(
        *_GOOGLE, ("openid", "email", "https://www.googleapis.com/auth/spreadsheets"), _GOOGLE_PROFILE, _GOOGLE_EXTRA
    ),
    "microsoft": Endpoint(
        f"{_LOGIN}/authorize",
        f"{_LOGIN}/token",
        ("offline_access", "User.Read", "Mail.Send", "Mail.Read"),
        "https://graph.microsoft.com/v1.0/me",
    ),
}


def redirect_uri(ctx: AppContext, provider: str) -> str:
    return f"{ctx.settings.public_base_url}/api/oauth/callback/{provider}"


def _tenant(credentials: dict[str, Any]) -> str:
    tenant = (credentials.get("tenant") or "common").strip()
    if not all(ch.isalnum() or ch in ".-" for ch in tenant):
        raise OAuthError("The tenant can only contain letters, digits, dots and hyphens")
    return tenant


def authorize_url(ctx: AppContext, workspace_id: int, user_id: int, provider: str, credentials: dict[str, Any]) -> str:
    endpoint = ENDPOINTS[provider]
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    # The state is encrypted, expires, and is bound to the admin who started the sign-in.
    state = ctx.crypto.encrypt(json.dumps({"w": workspace_id, "u": user_id, "p": provider, "v": verifier}))
    params = {
        "client_id": credentials["client_id"],
        "redirect_uri": redirect_uri(ctx, provider),
        "response_type": "code",
        "scope": " ".join(endpoint.scopes),
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        **dict(endpoint.extra),
    }
    base = endpoint.authorize.replace("{tenant}", _tenant(credentials))
    return f"{base}?{urlencode(params)}"


def read_state(ctx: AppContext, state: str, user_id: int, provider: str) -> dict[str, Any]:
    try:
        data = json.loads(ctx.crypto.decrypt(state, ttl=STATE_TTL))
    except (DecryptionError, ValueError) as exc:
        raise OAuthError("The sign-in took too long. Start it again.") from exc
    if data["u"] != user_id or data["p"] != provider:
        raise OAuthError("This sign-in was started by someone else")
    return data


def starter(ctx: AppContext, state: str) -> int | None:
    """The user a sign-in state was made for, if it is genuine and recent."""
    try:
        return int(json.loads(ctx.crypto.decrypt(state, ttl=STATE_TTL))["u"])
    except (DecryptionError, ValueError, KeyError, TypeError):
        return None


def _token_request(ctx: AppContext, provider: str, credentials: dict[str, Any], form: dict[str, str]) -> dict[str, Any]:
    url = ENDPOINTS[provider].token.replace("{tenant}", _tenant(credentials))
    body = {"client_id": credentials["client_id"], "client_secret": credentials["client_secret"], **form}
    try:
        response = ctx.http.post(url, data=body)
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OAuthError("The sign-in service did not answer. Try again.") from exc
    if response.status_code != 200 or "access_token" not in data:
        code = str(data.get("error", response.status_code))
        if code == "invalid_grant":
            raise OAuthError("Access expired or was withdrawn. Sign in again.")
        raise OAuthError(f"The sign-in was refused ({code[:60]})")
    return data


def finish(ctx: AppContext, state: dict[str, Any], code: str) -> str:
    """Exchange the code, store the tokens encrypted, and return the account's address."""
    provider, workspace_id = state["p"], state["w"]
    with ctx.db.session() as s:
        credentials = ctx.store.credentials(s, workspace_id, provider)
    if not credentials:
        raise OAuthError("Save the client ID and secret first")
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri(ctx, provider),
        "code_verifier": state["v"],
    }
    tokens = _token_request(ctx, provider, credentials, form)
    if not tokens.get("refresh_token"):
        raise OAuthError("No long-term access was granted. Remove ScoutOS from your account's apps and sign in again.")
    profile = ctx.http.get(
        ENDPOINTS[provider].profile, headers={"Authorization": f"Bearer {tokens['access_token']}"}
    ).json()
    account = profile.get("email") or profile.get("mail") or profile.get("userPrincipalName") or ""
    with ctx.db.session() as s:
        row = ctx.store.row(s, workspace_id, provider)
        if row is None:
            raise OAuthError("This integration was removed during sign-in")
        _save(ctx, s, row, tokens)
        row.config = {**row.config, "account_email": account}
        row.status, row.status_message = "connected", f"Signed in as {account}" if account else "Signed in"
    return account


def _save(ctx: AppContext, s: Any, row: Any, tokens: dict[str, Any]) -> None:
    values = {"access_token": tokens["access_token"], "expires_at": time.time() + int(tokens.get("expires_in", 3600))}
    if tokens.get("refresh_token"):  # Microsoft rotates it on every refresh
        values["refresh_token"] = tokens["refresh_token"]
    ctx.store.update_secrets(s, row, **values)


def access_token(ctx: AppContext, workspace_id: int, provider: str) -> str:
    with ctx.db.session() as s:
        credentials = ctx.store.credentials(s, workspace_id, provider)
    if not credentials or not credentials.get("refresh_token"):
        raise OAuthError("Sign in to this account first")
    if credentials.get("access_token") and credentials.get("expires_at", 0) > time.time() + 90:
        return credentials["access_token"]
    form = {"grant_type": "refresh_token", "refresh_token": credentials["refresh_token"]}
    tokens = _token_request(ctx, provider, credentials, form)
    with ctx.db.session() as s:
        row = ctx.store.row(s, workspace_id, provider)
        if row:
            _save(ctx, s, row, tokens)
    return tokens["access_token"]
