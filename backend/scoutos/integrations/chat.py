"""One notice, three chat formats."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import escape
from typing import Any

import httpx

from .dispatch import DeliveryError, deliver

COLORS = {"good": 0x00B894, "info": 0x257DE0, "warning": 0xF2A600, "bad": 0xD63031}


@dataclass
class Notice:
    title: str
    body: str = ""
    url: str = ""
    level: str = "info"
    fields: list[tuple[str, str]] = field(default_factory=list)
    creator_id: int | None = None  # lets the interactive bot attach its buttons


def _slack(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def discord_embed(n: Notice) -> dict[str, Any]:
    embed: dict[str, Any] = {"title": n.title[:250], "description": n.body[:4000], "color": COLORS[n.level]}
    if n.url:
        embed["url"] = n.url
    if n.fields:
        embed["fields"] = [{"name": k[:250], "value": v[:1000] or "-", "inline": True} for k, v in n.fields[:25]]
    return embed


def send_discord(http: httpx.Client, c: dict[str, Any], n: Notice) -> None:
    body = {"embeds": [discord_embed(n)], "allowed_mentions": {"parse": []}}  # a channel name can't ping anyone
    deliver(http, "Discord", "POST", c["webhook_url"], json=body)


def send_slack(http: httpx.Client, c: dict[str, Any], n: Notice) -> None:
    title = f"<{n.url}|{_slack(n.title)}>" if n.url else f"*{_slack(n.title)}*"
    blocks: list[dict[str, Any]] = [
        {"type": "section", "text": {"type": "mrkdwn", "text": f"{title}\n{_slack(n.body)}"[:2900]}}
    ]
    if n.fields:
        fields = [{"type": "mrkdwn", "text": f"*{_slack(k)}*\n{_slack(v)}"[:1900]} for k, v in n.fields[:10]]
        blocks.append({"type": "section", "fields": fields})
    deliver(http, "Slack", "POST", c["webhook_url"], json={"text": n.title, "blocks": blocks})


def send_telegram(http: httpx.Client, c: dict[str, Any], n: Notice) -> None:
    title = f'<a href="{escape(n.url)}">{escape(n.title)}</a>' if n.url else f"<b>{escape(n.title)}</b>"
    lines = [title, escape(n.body[:3000]), *(f"<b>{escape(k)}</b>: {escape(v[:200])}" for k, v in n.fields)]
    url = f"https://api.telegram.org/bot{c['bot_token']}/sendMessage"
    body = {
        "chat_id": c["chat_id"],
        "text": "\n".join(line for line in lines if line),
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    deliver(http, "Telegram", "POST", url, json=body)


SENDERS = {"discord_webhook": send_discord, "slack": send_slack, "telegram": send_telegram}
__all__ = ["SENDERS", "DeliveryError", "Notice", "discord_embed"]
