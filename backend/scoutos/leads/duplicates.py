"""Leads that may be the same one twice. Found from what the rows already hold, and always left to a person.

An exact match shares something only one lead should have: an address, a link, a person or the id of a place. A strong
match has the same handle on the same platform, or is a place of the same name where the other one is.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from itertools import combinations
from typing import Any, Literal
from urllib.parse import parse_qsl, urlsplit

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..core.clock import iso, utcnow
from ..db.models import IS_CREATOR, Creator, DuplicateDismissal, Entity, LeadNote, OutreachMessage, PromoCampaign
from ..discovery.fraud import _SHARED

Kind = Literal["creator", "entity"]
EXACT = ("email", "url", "person", "external_id")
LINK_PAGES = _SHARED | {"bio.link", "lnk.bio", "allmylinks.com", "campsite.bio", "taplink.cc", "solo.to", "msha.ke"}
TRACKING = re.compile(r"utm_|fbclid$|gclid$|igsh|si$|ref$|ref_src$|feature$|mc_[ce]id$", re.I)
NEAR = 150  # metres. Two finders rarely put the same door further apart
ELSEWHERE = 500  # branches of a chain share their website and address, but not their place
CROWD = 4  # an agency's address can stand on many leads. Each is then compared with the oldest one only


def url_key(url: str) -> str:
    """The same link, however it was written. Empty if it does not lead to anyone in particular."""
    try:
        parts = urlsplit(url.strip() if "://" in url else f"https://{url.strip()}")
        host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    except ValueError:
        return ""
    path = re.sub(r"/{2,}", "/", parts.path).rstrip("/")
    path = path.lower() if path.startswith("/@") else path
    kept = sorted(f"{k}={v}" for k, v in parse_qsl(parts.query) if not TRACKING.match(k))
    shared = any(host == page or host.endswith(f".{page}") for page in LINK_PAGES)
    if "." not in host or (shared and not path and not kept):
        return ""
    return host + path + ("?" + "&".join(kept) if kept else "")


def name_key(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name.casefold())
    return re.sub(r"[\W_]+", "", "".join(c for c in plain if not unicodedata.combining(c)))


def metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 2 * 6_371_000 * math.asin(min(1, math.sqrt(h)))


@dataclass
class _Look:
    id: int
    open: bool  # waits for a decision
    keys: dict[str, str]
    at: tuple[float, float] | None = None
    run_id: int | None = None


@dataclass
class Pair:
    first: int  # the one that was there before
    second: int
    reasons: list[str] = field(default_factory=list)

    @property
    def level(self) -> str:
        return "exact" if any(reason in EXACT for reason in self.reasons) else "strong"


def _waits(status: str, snoozed: datetime | None) -> bool:
    return status == "pending" and (snoozed is None or snoozed <= utcnow())


def _creators(s: Session, workspace_id: int) -> Iterator[_Look]:
    c = Creator
    found = select(c.id, c.status, c.snoozed_until, c.platform, c.handle, c.email, c.url, c.person_key)
    for row in s.execute(found.where(c.workspace_id == workspace_id, IS_CREATOR)):
        handle = row.handle.strip().lstrip("@").lower()
        keys = {"email": row.email.strip().lower(), "url": url_key(row.url), "person": row.person_key,
                "handle": f"{row.platform}:{handle}" if handle else ""}  # fmt: skip
        yield _Look(row.id, _waits(row.status, row.snoozed_until), keys)


def _entities(s: Session, workspace_id: int) -> Iterator[_Look]:
    e = Entity
    email = e.contacts_json["email"].as_string().label("email")
    found = select(e.id, e.status, e.snoozed_until, e.entity_type, e.title, e.url, e.city, e.lat, e.lng, e.external_id,
                   e.run_id, email)  # fmt: skip
    for row in s.execute(found.where(e.workspace_id == workspace_id)):
        name, city = name_key(row.title), name_key(row.city)
        own_id = row.external_id if len(row.external_id) >= 6 and not row.external_id.isdigit() else ""
        keys = {"email": (row.email or "").strip().lower(), "url": url_key(row.url),
                "external_id": "" if own_id == row.url[:200] else own_id,
                "place": f"{name}:{city}" if name and city else ""}  # fmt: skip
        keys = {key: f"{row.entity_type}:{value}" if value else "" for key, value in keys.items()}
        at = (row.lat, row.lng) if row.lat is not None and row.lng is not None else None
        yield _Look(row.id, _waits(row.status, row.snoozed_until), keys, at, row.run_id)


def _same(reason: str, a: _Look, b: _Look) -> bool:
    if not a.at or not b.at:
        return True  # nothing to measure, as with a list that has no coordinates
    return metres(a.at, b.at) <= (NEAR if reason == "place" else ELSEWHERE)


def _match(looks: Iterable[_Look]) -> tuple[dict[tuple[int, int], Pair], dict[int, _Look]]:
    groups: dict[tuple[str, str], list[_Look]] = defaultdict(list)
    known: dict[int, _Look] = {}
    for look in looks:
        known[look.id] = look
        for reason, key in look.keys.items():
            if key:
                groups[reason, key].append(look)
    pairs: dict[tuple[int, int], Pair] = {}
    for (reason, _), members in groups.items():
        if len(members) < 2:
            continue
        members.sort(key=lambda look: look.id)
        together = combinations(members, 2) if len(members) <= CROWD else ((members[0], m) for m in members[1:])
        for a, b in together:
            if _same(reason, a, b):
                pairs.setdefault((a.id, b.id), Pair(a.id, b.id)).reasons.append(reason)
    return pairs, known


def find(
    s: Session, workspace_id: int, kind: Kind, lead: int | None = None, run: int | None = None, waiting: bool = False
) -> list[Pair]:
    """Surest first, then newest. `waiting` keeps those with a lead that still needs a decision."""
    pairs, known = _match((_creators if kind == "creator" else _entities)(s, workspace_id))
    settled = select(DuplicateDismissal.first_id, DuplicateDismissal.second_id)
    for first, second in s.execute(settled.filter_by(workspace_id=workspace_id, kind=kind)):
        pairs.pop((first, second), None)
    found = [
        pair
        for pair in pairs.values()
        if (lead is None or lead in (pair.first, pair.second))
        and (run is None or known[pair.second].run_id == run)
        and (not waiting or known[pair.first].open or known[pair.second].open)
    ]
    return sorted(found, key=lambda pair: (pair.level != "exact", -pair.second))


# For comparing two side by side ---------------------------------------------------------


def _numbers(s: Session, kind: Kind, ids: list[int], contacts: dict[int, int]) -> dict[int, dict[str, int]]:
    """Notes, messages and bookings of each lead. For an entity, the last two belong to its contact."""
    column = LeadNote.creator_id if kind == "creator" else LeadNote.entity_id
    notes = dict(s.execute(select(column, func.count()).where(column.in_(ids)).group_by(column)).all())
    people = [contacts[i] for i in ids if i in contacts]
    counts = []
    for table in (OutreachMessage, PromoCampaign):
        mine = select(table.creator_id, func.count()).where(table.creator_id.in_(people)).group_by(table.creator_id)
        counts.append(dict(s.execute(mine).all()))
    messages, promos = counts
    return {i: {"notes": notes.get(i, 0), "messages": messages.get(contacts.get(i), 0),
                "promos": promos.get(contacts.get(i), 0)} for i in ids}  # fmt: skip


def briefs(s: Session, kind: Kind, ids: list[int]) -> dict[int, dict[str, Any]]:
    """What is compared, and nothing else."""
    if kind == "creator":
        rows: list[Any] = list(s.scalars(select(Creator).where(Creator.id.in_(ids))))
        numbers = _numbers(s, kind, ids, {i: i for i in ids})
        plain = ("id", "platform", "handle", "title", "url", "avatar_url", "country", "email", "discord", "instagram",
                 "twitter", "subscribers", "avg_views", "engagement_rate", "ai_score", "status", "stage")  # fmt: skip
        return {
            r.id: {f: getattr(r, f) for f in plain}
            | {"ref": f"creator:{r.id}", "entity_type": "creator", "found_at": iso(r.found_at)}
            | numbers[r.id]
            for r in rows
        }
    rows = list(s.scalars(select(Entity).where(Entity.id.in_(ids))))
    contacts = {r.id: r.contact_id for r in rows if r.contact_id}
    stages = dict(s.execute(select(Creator.id, Creator.stage).where(Creator.id.in_(contacts.values()))).all())
    numbers = _numbers(s, kind, ids, contacts)
    plain = ("id", "entity_type", "title", "subtitle", "url", "city", "country", "lat", "lng", "ai_score", "status",
             "external_id")  # fmt: skip
    return {
        r.id: {f: getattr(r, f) for f in plain}
        | {key: (r.contacts_json or {}).get(key) or "" for key in ("email", "phone", "discord")}
        | {"ref": f"entity:{r.id}", "platform": r.source_plugin, "stage": stages.get(r.contact_id, ""),
           "details": len(r.attributes_json or {}), "found_at": iso(r.discovered_at)}
        | numbers[r.id]
        for r in rows
    }  # fmt: skip


def dismiss(s: Session, workspace_id: int, kind: Kind, a: int, b: int) -> None:
    first, second = sorted((a, b))
    same = {"workspace_id": workspace_id, "kind": kind, "first_id": first, "second_id": second}
    if not s.scalar(select(DuplicateDismissal.id).filter_by(**same)):
        s.add(DuplicateDismissal(**same))


def reopen(s: Session, workspace_id: int, kind: Kind, a: int, b: int) -> None:
    first, second = sorted((a, b))
    for row in s.scalars(
        select(DuplicateDismissal).filter_by(workspace_id=workspace_id, kind=kind, first_id=first, second_id=second)
    ):
        s.delete(row)


def forget(s: Session, workspace_id: int, kind: Kind, gone: int, kept: int) -> None:
    """A lead was merged into another one. What was said about it now holds for the other."""
    d = DuplicateDismissal
    for row in list(
        s.scalars(
            select(d).where(
                d.workspace_id == workspace_id, d.kind == kind, or_(d.first_id == gone, d.second_id == gone)
            )
        )
    ):
        other = row.second_id if row.first_id == gone else row.first_id
        s.delete(row)
        s.flush()
        if other != kept:
            dismiss(s, workspace_id, kind, other, kept)
