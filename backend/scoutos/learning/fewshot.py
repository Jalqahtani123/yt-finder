"""Past decisions shown to the committee: 5 recent approvals and the 10 most relevant mistakes."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..core.clock import iso
from ..db.models import Creator, FeedbackEvent
from .rules import Facts

APPROVED_LIMIT, REJECTED_LIMIT = 5, 10


@dataclass
class Example:
    creator_id: int
    title: str
    line: str
    reason: str
    note: str
    created_at: str | None

    def as_dict(self) -> dict[str, Any]:
        return vars(self)


def _line(creator: Creator, event: FeedbackEvent) -> str:
    facts = [
        f"{creator.subscribers:,} subscribers",
        f"{creator.avg_views:,.0f} average views",
        f"{creator.shorts_ratio:.0%} Shorts",
        f"speaks {creator.spoken_language or 'unknown'}",
        f"from {creator.country or 'unknown'}",
    ]
    titles = "; ".join(v.title for v in creator.videos[:3])
    verdict = "strong fit" if event.score == 2 else "approved" if event.score > 0 else "rejected"
    if event.score < 0:
        reason = event.reason_code.replace("_", " ").lower()
        verdict += f" for {reason}" + (f" ({event.note})" if event.note else "")
    return f"{creator.title}: {', '.join(facts)}. Recent videos: {titles}. Verdict: {verdict}."


def _words(text: str) -> set[str]:
    return set(re.findall(r"[^\W\d_]{4,}", text))


def _relevance(facts: Facts, target: Facts, target_words: set[str]) -> float:
    words = _words(facts.text)
    overlap = len(words & target_words) / max(1, len(words | target_words))
    size = min(facts.subscribers, target.subscribers) / max(1, facts.subscribers, target.subscribers)
    same = (facts.language == target.language) * 0.1 + (facts.country == target.country) * 0.1
    shorts = 0.15 * (1 - abs(facts.shorts_ratio - target.shorts_ratio))
    return overlap * 2 + same + shorts + size * 0.1


def build_examples(s: Session, workspace_id: int, target: Facts | None = None) -> dict[str, list[Example]]:
    base = (
        select(FeedbackEvent, Creator)
        .join(Creator, Creator.id == FeedbackEvent.creator_id)
        .where(FeedbackEvent.workspace_id == workspace_id, FeedbackEvent.undone.is_(False))
        .order_by(FeedbackEvent.created_at.desc())
        .options(selectinload(Creator.videos))
    )
    approved = s.execute(base.where(FeedbackEvent.score > 0).limit(APPROVED_LIMIT)).all()
    rejected = s.execute(base.where(FeedbackEvent.score < 0).limit(150 if target else REJECTED_LIMIT)).all()
    if target:
        words = _words(target.text)
        rejected = sorted(rejected, key=lambda row: -_relevance(Facts.of(row[1]), target, words))

    def to_examples(rows) -> list[Example]:
        return [Example(c.id, c.title, _line(c, e), e.reason_code, e.note, iso(e.created_at)) for e, c in rows]

    return {"approved": to_examples(approved), "rejected": to_examples(rejected[:REJECTED_LIMIT])}
