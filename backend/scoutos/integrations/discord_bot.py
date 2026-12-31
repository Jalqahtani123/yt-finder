"""Optional Discord bot: alerts with Approve, Reject and Draft pitch buttons.

A normal bot account on the official gateway. It never logs in as a person. Only the user IDs listed in
Integrations can press a button; everyone else gets a private refusal.
"""

from __future__ import annotations

import asyncio
import logging
import re
from concurrent.futures import TimeoutError as FutureTimeout
from typing import Any

import discord
from sqlalchemy import select

from ..context import AppContext
from ..core.activity import audit
from ..db.models import Creator, Integration, Workspace
from ..learning.feedback import Action, FeedbackError, Reason, grade
from ..outreach.pitch import PitchError, create_draft
from .chat import Notice, discord_embed
from .dispatch import DeliveryError

log = logging.getLogger(__name__)
CUSTOM_ID = re.compile(r"scoutos:(approve|reject|draft|reason):(\d+)")


def allowed(credentials: dict[str, Any], user_id: int) -> bool:
    return str(user_id) in re.findall(r"\d+", str(credentials.get("allowed_user_ids", "")))


def act(ctx: AppContext, workspace_id: int, creator_id: int, action: str, reason: str, discord_user: int) -> str:
    """Apply a button press. Returns the sentence shown to the person who pressed it."""
    with ctx.db.session() as s:
        workspace, creator = s.get(Workspace, workspace_id), s.get(Creator, creator_id)
        if not workspace or not creator or creator.workspace_id != workspace_id:
            return "That creator no longer exists."
        name = creator.title
        try:
            if action == "approve":
                if creator.status == "approved":
                    return f"{name} is already approved."
                grade(s, workspace, creator, Action.APPROVE)
            elif action == "reason":
                grade(s, workspace, creator, Action.REJECT, Reason(reason))
            elif creator.status == "pending":  # drafting a pitch is a decision to contact them
                grade(s, workspace, creator, Action.APPROVE)
        except FeedbackError as exc:
            return str(exc)
        audit(s, None, f"discord.{action}", "creator", creator_id, workspace_id, discord_user=discord_user)
    if action == "draft":
        try:
            create_draft(ctx, workspace, creator_id)
        except PitchError as exc:
            return str(exc)
        return f"Drafted a pitch for {name}. Review it in ScoutOS before anything is sent."
    return f"Approved {name}." if action == "approve" else f"Rejected {name}. The AI will learn from that."


def buttons(creator_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=None)
    for action, label, style in (
        ("approve", "Approve", discord.ButtonStyle.success),
        ("reject", "Reject", discord.ButtonStyle.danger),
        ("draft", "Draft pitch", discord.ButtonStyle.secondary),
    ):
        view.add_item(discord.ui.Button(label=label, style=style, custom_id=f"scoutos:{action}:{creator_id}"))
    return view


def reasons(creator_id: int) -> discord.ui.View:
    view = discord.ui.View(timeout=300)
    options = [
        discord.SelectOption(label=r.replace("_", " ").capitalize(), value=r) for r in Reason if r != Reason.CUSTOM_NOTE
    ]
    view.add_item(discord.ui.Select(placeholder="Why?", options=options, custom_id=f"scoutos:reason:{creator_id}"))
    return view


class _Client(discord.Client):
    def __init__(self, ctx: AppContext, workspace_id: int, credentials: dict[str, Any]) -> None:
        super().__init__(intents=discord.Intents.none())  # buttons need no privileged access
        self.ctx, self.workspace_id, self.credentials = ctx, workspace_id, credentials

    async def on_ready(self) -> None:
        log.info("Discord bot connected for workspace %s", self.workspace_id)

    async def on_interaction(self, interaction: discord.Interaction) -> None:
        data = interaction.data or {}
        parsed = CUSTOM_ID.fullmatch(str(data.get("custom_id", "")))
        if not parsed:
            return
        respond = interaction.response
        if not allowed(self.credentials, interaction.user.id):
            await respond.send_message("You are not on this bot's list of reviewers.", ephemeral=True)
            return
        action, creator_id = parsed.group(1), int(parsed.group(2))
        if action == "reject":
            await respond.send_message("Pick a reason so the AI can learn.", view=reasons(creator_id), ephemeral=True)
            return
        await respond.defer(ephemeral=True, thinking=True)
        reason = str((data.get("values") or [""])[0])
        try:
            answer = await asyncio.to_thread(
                act, self.ctx, self.workspace_id, creator_id, action, reason, interaction.user.id
            )
        except Exception:
            log.exception("Discord action failed")
            answer = "Something went wrong. Check the ScoutOS log."
        await interaction.followup.send(answer, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


class DiscordBots:
    """One client per workspace that has saved bot credentials, on the server's event loop."""

    def __init__(self, ctx: AppContext) -> None:
        self.ctx = ctx
        self.clients: dict[int, _Client] = {}
        self._tasks: list[asyncio.Task[None]] = []
        self._loop: asyncio.AbstractEventLoop | None = None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        with self.ctx.db.session() as s:
            ids = s.scalars(select(Integration.workspace_id).filter_by(provider="discord_bot", enabled=True)).all()
            found = {i: self.ctx.store.credentials(s, i, "discord_bot") for i in ids}
        for workspace_id, credentials in found.items():
            if credentials:
                client = self.clients[workspace_id] = _Client(self.ctx, workspace_id, credentials)
                self._tasks.append(asyncio.create_task(self._run(client)))

    async def _run(self, client: _Client) -> None:
        try:
            await client.start(client.credentials["bot_token"])
        except discord.LoginFailure:
            log.error("Discord refused the bot token for workspace %s", client.workspace_id)
        except discord.DiscordException as exc:
            log.error("The Discord bot stopped (%s)", type(exc).__name__)
        finally:
            self.clients.pop(client.workspace_id, None)

    async def stop(self) -> None:
        for client in list(self.clients.values()):
            await client.close()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def serves(self, workspace_id: int) -> bool:
        client = self.clients.get(workspace_id)
        return bool(client and client.is_ready())

    def post(self, workspace_id: int, notice: Notice) -> None:
        """Called from the dispatch thread."""
        client = self.clients[workspace_id]

        async def send() -> None:
            channel_id = int(client.credentials["channel_id"])
            channel = client.get_channel(channel_id) or await client.fetch_channel(channel_id)
            await channel.send(
                embed=discord.Embed.from_dict(discord_embed(notice)),
                view=buttons(notice.creator_id or 0),
                allowed_mentions=discord.AllowedMentions.none(),
            )

        assert self._loop is not None
        try:
            asyncio.run_coroutine_threadsafe(send(), self._loop).result(timeout=20)
        except (discord.DiscordException, FutureTimeout, ValueError) as exc:
            raise DeliveryError(f"The Discord bot could not post ({type(exc).__name__})") from exc
