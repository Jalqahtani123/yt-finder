"""Fraud blacklist and same-person matching, built on channel fingerprints."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import delete, func, or_, select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.events import Event
from ..core.images import distance
from ..db.models import IS_CREATOR, Creator, FraudEntry
from ..youtube.contacts import FREE_MAIL

KINDS = ("handle", "email", "discord", "domain", "avatar")
AVATAR_DISTANCE = 6
_SHARED = {
    "youtube.com", "youtu.be", "twitch.tv", "kick.com", "tiktok.com", "instagram.com", "twitter.com", "x.com",
    "facebook.com", "discord.gg", "discord.com", "linktr.ee", "beacons.ai", "patreon.com", "ko-fi.com", "paypal.me",
    "streamlabs.com", "streamelements.com", "amzn.to", "amazon.com", "bit.ly", "goo.gl", "google.com", "github.com",
    "steampowered.com", "itch.io", "spotify.com", "threads.net", "reddit.com", "carrd.co", "t.me", "example.com",
}  # fmt: skip


@dataclass(frozen=True)
class Fingerprint:
    kind: str
    value: str


def _handle(value: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", value.lower().removeprefix("@"))


def _own_domain(host: str) -> str:
    host = host.lower().removeprefix("www.")
    return "" if any(host == d or host.endswith(f".{d}") for d in _SHARED | FREE_MAIL) else host


def normalise(kind: str, value: str) -> str:
    value = value.strip()
    if kind == "handle":
        return _handle(value)
    if kind == "domain":
        return (urlsplit(value).hostname or value.split("/")[0]).lower().removeprefix("www.")
    if kind == "discord":
        return re.sub(r"^(https?://)?(www\.)?", "", value.lower())
    return value.lower()


def fingerprints(c: Any, avatar_hash: str = "") -> list[Fingerprint]:
    """`c` is a Creator, or anything with the same handle, email, discord and emails attributes."""
    found = {Fingerprint("handle", _handle(c.handle))} if _handle(c.handle) else set()
    for email in {c.email, *(c.emails or [])} - {""}:
        found.add(Fingerprint("email", email.lower()))
        if domain := _own_domain(email.rsplit("@", 1)[-1]):
            found.add(Fingerprint("domain", domain))
    if c.discord:
        found.add(Fingerprint("discord", normalise("discord", c.discord)))
    if avatar_hash:
        found.add(Fingerprint("avatar", avatar_hash))
    return sorted(found, key=lambda f: KINDS.index(f.kind))


def match(s: Session, workspace_id: int, prints: list[Fingerprint]) -> FraudEntry | None:
    exact = [(FraudEntry.kind == f.kind) & (FraudEntry.value == f.value) for f in prints if f.kind != "avatar"]
    if exact:
        hit = s.scalar(select(FraudEntry).where(FraudEntry.workspace_id == workspace_id, or_(*exact)).limit(1))
        if hit:
            return hit
    avatar = next((f.value for f in prints if f.kind == "avatar"), "")
    if avatar:
        for entry in s.scalars(select(FraudEntry).filter_by(workspace_id=workspace_id, kind="avatar")):
            if distance(entry.value, avatar) <= AVATAR_DISTANCE:
                return entry
    return None


def add(
    s: Session,
    workspace_id: int,
    kind: str,
    value: str,
    reason: str,
    creator_id: int | None = None,
    entity_id: int | None = None,
) -> None:
    s.execute(
        insert(FraudEntry)
        .values(
            workspace_id=workspace_id,
            kind=kind,
            value=value[:200],
            reason=reason[:300],
            creator_id=creator_id,
            entity_id=entity_id,
        )
        .on_conflict_do_nothing()
    )


def blacklist(s: Session, creator: Creator, reason: str) -> int:
    """Block every fingerprint of a banned creator, except a domain that an approved creator also uses."""
    added = 0
    for f in fingerprints(creator, creator.avatar_hash):
        if f.kind == "domain" and s.scalar(
            select(Creator.id)
            .where(
                Creator.workspace_id == creator.workspace_id,
                Creator.status == "approved",
                Creator.email.endswith(f"@{f.value}"),
            )
            .limit(1)
        ):
            continue
        add(s, creator.workspace_id, f.kind, f.value, reason, creator.id)
        added += 1
    return added


def release(s: Session, creator_id: int) -> None:
    s.execute(delete(FraudEntry).where(FraudEntry.creator_id == creator_id))


def same_person(s: Session, workspace_id: int, c: Any, platform: str) -> Creator | None:
    """A profile on another platform that shares a contact, or a distinctive handle, with this one."""
    tests = []
    if c.email:
        tests.append(Creator.email == c.email)
    if c.discord:
        tests.append(Creator.discord == c.discord)
    if c.instagram:
        tests.append(func.lower(Creator.instagram) == c.instagram.lower())
    if c.twitter:
        tests.append(func.lower(Creator.twitter) == c.twitter.lower())
    if len(_handle(c.handle)) >= 6:
        tests.append(func.lower(func.ltrim(Creator.handle, "@")) == _handle(c.handle))
    if not tests:
        return None
    return s.scalar(
        select(Creator)
        .where(Creator.workspace_id == workspace_id, IS_CREATOR, Creator.platform != platform, or_(*tests))
        .order_by((Creator.status == "approved").desc(), Creator.id)
        .limit(1)
    )


def listen(ctx: AppContext) -> None:
    """A hard ban adds the creator to the blacklist, and undoing it takes them off."""

    def banned(event: Event) -> None:
        with ctx.db.session() as s:
            creator = s.get(Creator, event.data["creator_id"])
            if creator:
                blacklist(s, creator, event.data["reason"])

    def unbanned(event: Event) -> None:
        with ctx.db.session() as s:
            release(s, event.data["creator_id"])

    ctx.bus.on("creator.banned", banned)
    ctx.bus.on("creator.unbanned", unbanned)


def new_person_key() -> str:
    return uuid.uuid4().hex
