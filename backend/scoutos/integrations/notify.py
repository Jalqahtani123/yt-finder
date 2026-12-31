"""Turns internal events into chat alerts and CRM updates. DRY_RUN stops all of them."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from ..context import AppContext
from ..core.activity import record
from ..core.crypto import DecryptionError
from ..core.events import Event
from ..db.models import Creator, Workspace
from .chat import SENDERS, Notice
from .crm import SYNCS, lead, to_webhook
from .dispatch import DeliveryError, Dispatcher
from .oauth import OAuthError

log = logging.getLogger(__name__)
ALERT_KINDS = ("creators", "quota", "digest", "promo", "replies")


def alert_settings(ctx: AppContext, workspace: Workspace) -> dict[str, Any]:
    defaults = dict.fromkeys(ALERT_KINDS, True) | {"threshold": ctx.settings.alert_score_threshold}
    return {**defaults, **workspace.settings.get("alerts", {})}


def creator_notice(ctx: AppContext, c: Creator) -> Notice:
    fields = [
        ("Score", str(c.ai_score)),
        ("Subscribers", f"{c.subscribers:,}"),
        ("Average views", f"{c.avg_views:,.0f}"),
        ("Integrity", c.integrity_badge.replace("_", " ").capitalize()),
        ("Speaks", c.spoken_language or "unknown"),
        ("Email", c.email or "not found"),
    ]
    return Notice(
        title=f"{c.title} scored {c.ai_score}",
        body=c.committee.get("closer", {}).get("reasoning", ""),
        url=f"{ctx.settings.public_base_url}/queue?creator={c.id}",
        level="good",
        fields=fields,
        creator_id=c.id,
    )


class Notifier:
    def __init__(self, ctx: AppContext, dispatcher: Dispatcher) -> None:
        self.ctx, self.dispatcher = ctx, dispatcher
        self.bot: Any = None  # the interactive Discord bot, when it is running
        on = ctx.bus.on
        on("creator.found", self._creator_found)
        on("quota.warning", self._quota)
        on("promo.alert", lambda e: self._simple(e, "promo", "bad"))
        on("outreach.reply", lambda e: self._simple(e, "replies", "info"))
        for name in ("creator.approved", "creator.stage"):
            on(name, self._crm)

    # Events ----------------------------------------------------------------------

    def _workspace(self, workspace_id: int | None) -> Workspace | None:
        with self.ctx.db.session() as s:
            return s.get(Workspace, workspace_id) if workspace_id else None

    def _creator_found(self, event: Event) -> None:
        workspace = self._workspace(event.workspace_id)
        if not workspace or event.data["score"] < alert_settings(self.ctx, workspace)["threshold"]:
            return

        def job() -> None:
            with self.ctx.db.session() as s:
                creator = s.get(Creator, event.data["creator_id"])
                notice = creator_notice(self.ctx, creator) if creator else None
            if notice:
                self.send(workspace, "creators", notice)

        self.dispatcher.submit(job)

    def _quota(self, event: Event) -> None:
        workspace, d = self._workspace(event.workspace_id), event.data
        if workspace:
            notice = Notice(
                f"YouTube {d['bucket']} quota is at {d['used']:,} of {d['limit']:,}",
                "Scouting pauses when it runs out and resumes at midnight Pacific.",
                level="warning",
            )
            self.dispatcher.submit(lambda: self.send(workspace, "quota", notice))

    def _simple(self, event: Event, kind: str, level: str) -> None:
        workspace = self._workspace(event.workspace_id)
        if workspace:
            url = self.ctx.settings.public_base_url + event.data.get("path", "")
            notice = Notice(event.data["title"], event.data.get("body", ""), url, level)
            self.dispatcher.submit(lambda: self.send(workspace, kind, notice))

    def _crm(self, event: Event) -> None:
        workspace_id, creator_id = event.workspace_id, event.data["creator_id"]
        self.dispatcher.submit(lambda: self.sync(workspace_id, creator_id, event.type))

    # Delivery --------------------------------------------------------------------

    def _connected(self, workspace_id: int, names: Any) -> dict[str, dict[str, Any]]:
        found = {}
        with self.ctx.db.session() as s:
            for name in names:
                try:
                    credentials = self.ctx.store.credentials(s, workspace_id, name)
                except DecryptionError:
                    continue  # the Integrations page already shows this problem
                if credentials:
                    found[name] = credentials
        return found

    def _attempt(self, workspace_id: int, what: str, send: Callable[[], None]) -> bool:
        if self.ctx.settings.dry_run:
            self._log(workspace_id, f"Dry run: {what} was not sent", "info")
            return False
        try:
            send()
        except (DeliveryError, OAuthError) as exc:
            self._log(workspace_id, f"Could not send {what}. {exc}", "warning")
            return False
        except Exception as exc:
            log.exception("Delivery failed")
            self._log(workspace_id, f"Could not send {what} ({type(exc).__name__})", "warning")
            return False
        return True

    def _log(self, workspace_id: int, message: str, level: str) -> None:
        with self.ctx.db.session() as s:
            record(s, workspace_id, "alert", message, level)

    def send(self, workspace: Workspace, kind: str, notice: Notice) -> int:
        """Post to every connected chat. Returns how many accepted it."""
        if not alert_settings(self.ctx, workspace)[kind]:
            return 0
        sent = 0
        connected = self._connected(workspace.id, SENDERS)
        if self.bot and notice.creator_id and self.bot.serves(workspace.id):
            connected.pop("discord_webhook", None)  # the bot posts the same alert, with buttons
            sent += self._attempt(workspace.id, "the Discord alert", lambda: self.bot.post(workspace.id, notice))
        for name, credentials in connected.items():
            label = {"discord_webhook": "Discord", "slack": "Slack", "telegram": "Telegram"}[name]
            sent += self._attempt(
                workspace.id,
                f"the {label} alert \u201c{notice.title}\u201d",
                lambda n=name, c=credentials: SENDERS[n](self.ctx.http, c, notice),
            )
        return sent

    def sync(self, workspace_id: int, creator_id: int, event: str) -> None:
        connected = self._connected(workspace_id, [*SYNCS, "webhook"])
        if not connected:
            return
        with self.ctx.db.session() as s:
            creator = s.get(Creator, creator_id)
            if not creator or creator.status != "approved":
                return
            data = lead(creator, self.ctx.settings.public_base_url)
        for name, credentials in connected.items():
            if name == "webhook":
                self._attempt(
                    workspace_id,
                    f"{data['name']} to your webhook",
                    lambda c=credentials: to_webhook(self.ctx, c, event, data),
                )
            else:
                label = {"google_sheets": "Google Sheets", "notion": "Notion", "airtable": "Airtable"}[name]
                self._attempt(
                    workspace_id,
                    f"{data['name']} to {label}",
                    lambda n=name, c=credentials: SYNCS[n](self.ctx, workspace_id, c, data),
                )
