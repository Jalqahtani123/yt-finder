"""Connection tests. All are read-only, except the outbound webhook ping, which DRY_RUN holds back."""

from __future__ import annotations

import imaplib
import re
import smtplib
import ssl
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import quote

import httpx

from ..context import AppContext
from ..core.clock import iso, utcnow
from ..db.models import Workspace
from ..discovery.connectors import CONNECTORS, ConnectorError
from ..llm.base import LLMError, LLMRequest
from ..llm.providers import build_provider
from ..outreach.mailers import connect_imap, connect_smtp
from ..youtube.client import YouTubeClient, YouTubeError
from ..youtube.quota import QuotaExhausted
from .crm import NOTION_VERSION, to_webhook
from .dispatch import DeliveryError
from .oauth import OAuthError, access_token
from .registry import AI_PROVIDERS


class TestFailed(RuntimeError):
    __test__ = False


Tester = Callable[[AppContext, Workspace, dict[str, Any]], str]
TESTERS: dict[str, Tester] = {}


def tester(provider: str) -> Callable[[Tester], Tester]:
    def register(fn: Tester) -> Tester:
        TESTERS[provider] = fn
        return fn

    return register


def _ai(name: str) -> Tester:
    def run(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
        provider = build_provider(name, credentials, ctx.http, ctx.settings.llm_timeout_seconds)
        if provider is None:
            raise TestFailed("Add an API key first")
        reply = provider.complete(LLMRequest("Answer in one word.", "Reply with the word ready."))
        return f"{reply.model} replied in {reply.latency_ms:,} ms"

    return run


for _name in AI_PROVIDERS:
    TESTERS[_name] = _ai(_name)


@tester("youtube")
def _youtube(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    YouTubeClient(credentials["api_key"], ctx.quota(workspace.id), ctx.http, max_attempts=1).ping()
    return "The key works and YouTube Data API v3 is enabled"


def _connector(name: str) -> Tester:
    def run(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
        connector = CONNECTORS[name](credentials, ctx.http)
        connector.token()
        return f"{connector.name} accepted your app"

    return run


for _name in CONNECTORS:
    TESTERS[_name] = _connector(_name)


def _check(name: str, response: httpx.Response, hints: dict[int, str]) -> dict[str, Any]:
    if response.status_code >= 300:
        hint = hints.get(response.status_code, "Check the details you entered.")
        raise TestFailed(f"{name} returned {response.status_code}. {hint}")
    try:
        return response.json()
    except ValueError:
        return {}


_BAD_TOKEN = {401: "The token is wrong or was revoked.", 403: "The token lacks a permission."}


def _bearer(token: str, **extra: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **extra}


@tester("smtp")
def _smtp(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    try:
        with connect_smtp(credentials) as smtp:
            smtp.noop()
        message = "Signed in to the outgoing server"
        if credentials.get("imap_host"):
            imap = connect_imap(credentials)
            imap.logout()
            return message + " and the inbox"
    except smtplib.SMTPAuthenticationError as exc:
        raise TestFailed("The mail server refused the username or password. You may need an app password.") from exc
    except imaplib.IMAP4.error as exc:
        raise TestFailed("Sending works, but the inbox refused the username or password") from exc
    except ssl.SSLError as exc:
        raise TestFailed("The secure connection failed. Check the port and the security setting.") from exc
    except smtplib.SMTPException as exc:
        raise TestFailed(f"The mail server refused the connection ({type(exc).__name__})") from exc
    return message + ". Add an IMAP host to detect replies."


@tester("gmail")
def _gmail(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    headers = _bearer(access_token(ctx, workspace.id, "gmail"))
    response = ctx.http.get("https://gmail.googleapis.com/gmail/v1/users/me/profile", headers=headers)
    data = _check("Gmail", response, {403: "Enable the Gmail API in your Google Cloud project."})
    return f"Connected to {data.get('emailAddress', 'Gmail')}"


@tester("microsoft")
def _microsoft(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    headers = _bearer(access_token(ctx, workspace.id, "microsoft"))
    data = _check("Microsoft", ctx.http.get("https://graph.microsoft.com/v1.0/me", headers=headers), _BAD_TOKEN)
    return f"Connected to {data.get('mail') or data.get('userPrincipalName', 'Microsoft 365')}"


@tester("google_sheets")
def _sheets(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{quote(credentials['spreadsheet_id'], safe='')}"
    headers = _bearer(access_token(ctx, workspace.id, "google_sheets"))
    response = ctx.http.get(url, params={"fields": "properties.title,sheets.properties.title"}, headers=headers)
    hints = {403: "Enable the Google Sheets API, and check that this account can edit the sheet.",
             404: "No spreadsheet has that ID."}  # fmt: skip
    data = _check("Google Sheets", response, hints)
    tabs = [t["properties"]["title"] for t in data.get("sheets", [])]
    wanted = credentials.get("sheet_name") or "Sheet1"
    if wanted not in tabs:
        raise TestFailed(f"There is no tab named {wanted}. This sheet has: {', '.join(tabs[:8])}")
    return f"Ready to add rows to {data['properties']['title']}"


@tester("discord_webhook")
def _discord_webhook(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    url = credentials["webhook_url"]
    if not re.match(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\d+/", url):
        raise TestFailed("That is not a Discord webhook URL")
    data = _check(
        "Discord", ctx.http.get(url), {404: "The webhook was deleted.", 401: "The webhook URL is incomplete."}
    )
    return f"Found the webhook {data.get('name', '')}".strip()


@tester("discord_bot")
def _discord_bot(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    headers, api = {"Authorization": f"Bot {credentials['bot_token']}"}, "https://discord.com/api/v10"
    me = _check("Discord", ctx.http.get(f"{api}/users/@me", headers=headers), _BAD_TOKEN)
    hints = {403: "Invite the bot to that channel's server.", 404: "No channel has that ID."}
    where = _check(
        "Discord", ctx.http.get(f"{api}/channels/{quote(credentials['channel_id'], safe='')}", headers=headers), hints
    )
    note = "" if ctx.settings.discord_bot_enabled else " Set DISCORD_BOT_ENABLED=true and restart to turn on buttons."
    return f"{me.get('username')} can see #{where.get('name')}.{note}"


@tester("slack")
def _slack(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    """Slack has no read endpoint for webhooks. An empty message is refused, but only by a webhook that exists."""
    url = credentials["webhook_url"]
    if not url.startswith("https://hooks.slack.com/"):
        raise TestFailed("That is not a Slack webhook URL")
    response = ctx.http.post(url, json={})
    if response.status_code == 400 and response.text.strip() in (
        "no_text",
        "invalid_payload",
        "missing_text_or_fallback",
    ):
        return "The webhook exists and is ready"
    raise TestFailed(f"Slack returned {response.status_code}. Create a new webhook and paste its URL.")


@tester("telegram")
def _telegram(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    api = f"https://api.telegram.org/bot{credentials['bot_token']}"
    me = _check(
        "Telegram", ctx.http.get(f"{api}/getMe"), {401: "The bot token is wrong.", 404: "The bot token is wrong."}
    )
    hints = {400: "The bot can't see that chat. Add it to the chat first.", 403: "The bot was removed from that chat."}
    chat = _check("Telegram", ctx.http.get(f"{api}/getChat", params={"chat_id": credentials["chat_id"]}), hints)[
        "result"
    ]
    return f"@{me['result']['username']} can post to {chat.get('title') or chat.get('username') or 'that chat'}"


@tester("notion")
def _notion(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    url = f"https://api.notion.com/v1/databases/{quote(credentials['database_id'], safe='')}"
    headers = _bearer(credentials["token"], **{"Notion-Version": NOTION_VERSION})
    hints = {**_BAD_TOKEN, 404: "Share the database with your integration.", 400: "That is not a database ID."}
    columns = _check("Notion", ctx.http.get(url, headers=headers), hints).get("properties", {})
    wanted = {"Name": "title", "Stage": "select", "URL": "url", "Email": "email", "Score": "number"}
    wrong = [f"{name} ({kind})" for name, kind in wanted.items() if columns.get(name, {}).get("type") != kind]
    if wrong:
        raise TestFailed(f"Add these columns to the database: {', '.join(wrong)}")
    return "The database has every column ScoutOS needs"


@tester("airtable")
def _airtable(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    base, table = (quote(credentials[k], safe="") for k in ("base_id", "table"))
    response = ctx.http.get(
        f"https://api.airtable.com/v0/{base}/{table}", params={"maxRecords": 1}, headers=_bearer(credentials["token"])
    )
    _check("Airtable", response, {**_BAD_TOKEN, 404: "Check the base ID and the table name."})
    return f"Connected to the {credentials['table']} table"


@tester("webhook")
def _webhook(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    """The one test that has to send something: a webhook cannot be checked any other way."""
    if not credentials["url"].startswith(("https://", "http://")):
        raise TestFailed("Enter a full address that starts with https://")
    if ctx.settings.dry_run:
        return "Saved. Dry run is on, so no test event was sent."
    to_webhook(ctx, credentials, "ping", {"message": "ScoutOS is connected", "at": iso(utcnow())})
    return "Your endpoint accepted a ping event"


def run_test(
    ctx: AppContext, workspace: Workspace, provider: str, credentials: dict[str, Any]
) -> tuple[bool, str, int]:
    started = time.perf_counter()
    try:
        ok, message = True, TESTERS[provider](ctx, workspace, credentials)
    except (TestFailed, LLMError, YouTubeError, QuotaExhausted, ConnectorError, OAuthError, DeliveryError) as exc:
        ok, message = False, str(exc)
    except httpx.TimeoutException:
        ok, message = False, "The server took too long to answer"
    except httpx.HTTPError as exc:
        ok, message = False, f"Could not connect ({type(exc).__name__})"
    except OSError as exc:
        ok, message = False, f"Could not connect: {exc.strerror or type(exc).__name__}"
    return ok, message, int((time.perf_counter() - started) * 1000)
