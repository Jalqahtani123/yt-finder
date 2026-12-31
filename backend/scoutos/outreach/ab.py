"""Thompson sampling over pitch variants, by the share of sends that got a positive reply."""

from __future__ import annotations

import random
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import PitchTemplate


def choose(s: Session, workspace_id: int, kind: str = "initial", rng: random.Random | None = None):
    rng = rng or random.Random()
    options = s.scalars(select(PitchTemplate).filter_by(workspace_id=workspace_id, kind=kind, active=True)).all()
    if not options:
        return None
    return max(options, key=lambda t: rng.betavariate(1 + t.positives, 1 + max(0, t.sends - t.positives)))


def win_chances(templates: list[PitchTemplate], draws: int = 4000) -> dict[int, float]:
    """The probability that each variant is the best one, given the evidence so far."""
    active = [t for t in templates if t.active]
    if not active:
        return {}
    rng, wins = random.Random(7), dict.fromkeys((t.id for t in active), 0)
    for _ in range(draws):
        best = max(active, key=lambda t: rng.betavariate(1 + t.positives, 1 + max(0, t.sends - t.positives)))
        wins[best.id] += 1
    return {k: round(v / draws, 3) for k, v in wins.items()}


def template_out(t: PitchTemplate, chance: float | None = None) -> dict[str, Any]:
    fields = ("id", "name", "kind", "subject", "body", "active", "sends", "replies", "positives")
    return {f: getattr(t, f) for f in fields} | {
        "reply_rate": round(t.replies / t.sends, 3) if t.sends else None,
        "positive_rate": round(t.positives / t.sends, 3) if t.sends else None,
        "win_chance": chance,
    }
