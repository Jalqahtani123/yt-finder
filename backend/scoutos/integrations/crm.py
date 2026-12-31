"""Push approved creators to Google Sheets, Notion, Airtable and outbound webhooks."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from urllib.parse import quote

from ..context import AppContext
from ..core.clock import iso, utcnow
from ..db.models import Creator, SystemState
from .dispatch import deliver

NOTION_VERSION = "2022-06-28"


def lead(c: Creator, base_url: str) -> dict[str, Any]:
    return {
        "id": c.id,
        "name": c.title,
        "platform": c.platform,
        "handle": c.handle,
        "url": c.url,
        "email": c.email,
        "discord": c.discord,
        "country": c.country,
        "language": c.spoken_language or c.declared_language,
        "subscribers": c.subscribers,
        "avg_views": round(c.avg_views),
        "score": c.ai_score,
        "stage": c.stage or c.status,
        "scoutos_url": f"{base_url}/queue?creator={c.id}",
    }


def _key(workspace_id: int, provider: str, creator_id: int) -> str:
    return f"crm:{workspace_id}:{provider}:{creator_id}"


def _known(ctx: AppContext, key: str) -> str:
    with ctx.db.session() as s:
        row = s.get(SystemState, key)
        return row.value.get("id", "") if row else ""


def _remember(ctx: AppContext, key: str, record_id: str) -> None:
    with ctx.db.session() as s:
        s.merge(SystemState(key=key, value={"id": record_id}))


def _cell(value: Any) -> Any:
    """Stop a channel named "=IMPORTXML(...)" from becoming a live formula in someone's sheet."""
    return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@\t\r" else value


def to_sheets(ctx: AppContext, ws: int, c: dict[str, Any], data: dict[str, Any]) -> None:
    from .oauth import access_token

    key = _key(ws, "google_sheets", data["id"])
    if _known(ctx, key):
        return  # one row per approved creator
    columns = ("name", "platform", "url", "email", "discord", "country", "language", "subscribers", "avg_views",
               "score", "stage", "scoutos_url")  # fmt: skip
    row = [utcnow().strftime("%Y-%m-%d"), *(_cell(data[k]) for k in columns)]
    target = quote(f"{c.get('sheet_name') or 'Sheet1'}!A1", safe="")
    deliver(
        ctx.http,
        "Google Sheets",
        "POST",
        f"https://sheets.googleapis.com/v4/spreadsheets/{quote(c['spreadsheet_id'], safe='')}/values/{target}:append",
        params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
        json={"values": [row]},
        headers={"Authorization": f"Bearer {access_token(ctx, ws, 'google_sheets')}"},
    )
    _remember(ctx, key, "row")


def to_notion(ctx: AppContext, ws: int, c: dict[str, Any], data: dict[str, Any]) -> None:
    key = _key(ws, "notion", data["id"])
    page = _known(ctx, key)
    body: dict[str, Any] = {
        "properties": {
            "Name": {"title": [{"text": {"content": data["name"]}}]},
            "Stage": {"select": {"name": data["stage"].capitalize()}},
            "URL": {"url": data["url"] or None},
            "Email": {"email": data["email"] or None},
            "Score": {"number": data["score"]},
        }
    }
    if not page:
        body["parent"] = {"database_id": c["database_id"]}
    response = deliver(
        ctx.http,
        "Notion",
        "PATCH" if page else "POST",
        "https://api.notion.com/v1/pages" + (f"/{page}" if page else ""),
        json=body,
        headers={"Authorization": f"Bearer {c['token']}", "Notion-Version": NOTION_VERSION},
    )
    if not page:
        _remember(ctx, key, response.json()["id"])


def to_airtable(ctx: AppContext, ws: int, c: dict[str, Any], data: dict[str, Any]) -> None:
    key = _key(ws, "airtable", data["id"])
    record_id = _known(ctx, key)
    fields = {"Name": data["name"], "Stage": data["stage"].capitalize(), "URL": data["url"], "Email": data["email"],
              "Score": data["score"]}  # fmt: skip
    url = f"https://api.airtable.com/v0/{quote(c['base_id'], safe='')}/{quote(c['table'], safe='')}"
    response = deliver(
        ctx.http,
        "Airtable",
        "PATCH" if record_id else "POST",
        url + (f"/{record_id}" if record_id else ""),
        json={"fields": fields},
        headers={"Authorization": f"Bearer {c['token']}"},
    )
    if not record_id:
        _remember(ctx, key, response.json()["id"])


def signed(url_secret: str, body: bytes) -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if url_secret:
        headers["X-ScoutOS-Signature"] = "sha256=" + hmac.new(url_secret.encode(), body, hashlib.sha256).hexdigest()
    return headers


def to_webhook(ctx: AppContext, c: dict[str, Any], event: str, data: dict[str, Any]) -> None:
    body = json.dumps({"event": event, "sent_at": iso(utcnow()), "data": data}).encode()
    deliver(ctx.http, "The webhook", "POST", c["url"], content=body, headers=signed(c.get("signing_secret", ""), body))


SYNCS = {"google_sheets": to_sheets, "notion": to_notion, "airtable": to_airtable}
