"""Invented venues for the demo workspace, so the map and the queue have something to show without a network."""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..db.models import ActivityLog, Entity, Workspace
from ..entities.ingest import PLAIN
from ..entities.review import EntityReason, grade
from ..entities.schemas import EntityDraft, fingerprint
from ..entities.scoring import Taste, by_rules
from ..learning.feedback import Action

FIRST = ("Marmalade", "Copper", "Juniper", "Paper", "Lantern", "Harbour", "Tiled", "Velvet", "Quiet", "Orchard", "Blue Door",
         "Saffron", "Willow", "Tin", "Corner")  # fmt: skip
KINDS = {
    "board_game_cafe": ("Dice Cafe", "Board game cafe", ("game nights", "events")),
    "books": ("Books", "Independent bookshop", ("readings", "events")),
    "comic": ("Comics", "Comic shop", ("signings", "events")),
    "cafe": ("Coffee", "Cafe", ("wifi", "laptops welcome")),
    "video_games": ("Arcade", "Retro arcade", ("tournaments", "events")),
    "fast_food": ("Grill", "Fast food", ("takeaway",)),
}
AREAS = (("Lisbon", "PT", 38.733, -9.146), ("Porto", "PT", 41.157, -8.622), ("Madrid", "ES", 40.424, -3.694))


def draft(rng: random.Random, number: int) -> EntityDraft:
    kind = rng.choices(list(KINDS), (5, 5, 3, 6, 3, 5))[0]
    suffix, subtitle, tags = KINDS[kind]
    city, country, lat, lng = rng.choices(AREAS, (6, 3, 2))[0]
    name = f"{rng.choice(FIRST)} {suffix}"
    host = f"{name.lower().replace(' ', '')}{number}.example"
    reachable = kind != "fast_food"
    return EntityDraft(
        entity_type="place",
        external_id=f"demo/{number}",
        title=name,
        subtitle=subtitle,
        url=f"https://{host}" if reachable else "",
        lat=round(lat + rng.uniform(-0.018, 0.018), 5),
        lng=round(lng + rng.uniform(-0.025, 0.025), 5),
        city=city,
        country=country,
        contacts={
            "email": f"hello@{host}" if reachable and rng.random() < 0.75 else "",
            "phone": f"+00 555 01{number:02d}",
            "socials": {"instagram": host.split(".")[0]} if rng.random() < 0.5 else {},
        },
        attributes={
            "category": kind,
            "opening_hours": rng.choice(("Mo-Su 10:00-22:00", "Tu-Sa 11:00-19:00", "Mo-Fr 08:00-18:00")),
            "address": f"{rng.randint(2, 180)} Demo Street",
            "tags": list(tags),
        },
    )


def seed_places(s: Session, workspace: Workspace, now: datetime, count: int = 48) -> None:
    rng = random.Random(77)
    quiet_from = s.scalar(select(func.max(ActivityLog.id))) or 0
    for number in range(1, count + 1):
        d = draft(rng, number)
        verdict = by_rules(d, "independent venues for game events", Taste())
        if d.attributes["category"] == "fast_food":
            part = {"key": "rule", "points": -28, "of": 28, "rule": "Skip places whose category is fast food"}
            verdict = verdict._replace(score=verdict.score - 28, parts=[*verdict.parts, part])
        found = now - timedelta(days=(count - number) // 4, minutes=rng.randint(5, 300))
        row = Entity(
            workspace_id=workspace.id,
            source_plugin="map-places-scout",
            ai_score=verdict.score,
            ai_reason=verdict.reason,
            score_parts=verdict.parts,
            fingerprint=fingerprint(d),
            contacts_json=d.contacts.model_dump(),
            attributes_json=d.attributes,
            discovered_at=found,
            updated_at=found,
            **d.model_dump(include=set(PLAIN)),
        )
        s.add(row)
        s.flush()
        if number > count - 16:
            continue  # leave some to review
        if d.attributes["category"] == "fast_food":
            event = grade(s, workspace, row, Action.REJECT, EntityReason.WRONG_CATEGORY)
        elif rng.random() < 0.2:
            event = grade(s, workspace, row, Action.REJECT, EntityReason.LOW_QUALITY)
        else:
            event = grade(s, workspace, row, Action.APPROVE)
        event.created_at = row.reviewed_at = min(now, found + timedelta(hours=2))
    # These decisions are history, so they do not belong at the top of today's activity.
    s.execute(delete(ActivityLog).where(ActivityLog.id > quiet_from))
