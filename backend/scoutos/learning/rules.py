"""Negative filters: matching candidates against rules, and learning new rules from rejections."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.schemas import Candidate
from ..core.activity import record
from ..core.events import emit
from ..db.models import AIFeedbackRule, Creator, FeedbackEvent, Workspace

PROMOTE_AT = 3
NUMERIC = {"shorts_ratio", "subscribers", "avg_views", "engagement_rate"}
FIELDS = {"text", "language", "country"} | NUMERIC
_STOPWORDS = {
    "the",
    "and",
    "for",
    "you",
    "your",
    "with",
    "this",
    "that",
    "from",
    "are",
    "was",
    "have",
    "has",
    "not",
    "but",
    "what",
    "when",
    "how",
    "who",
    "why",
    "all",
    "can",
    "will",
    "just",
    "new",
    "more",
    "one",
    "out",
    "get",
    "got",
    "our",
    "about",
    "into",
    "over",
    "they",
    "them",
    "their",
    "there",
    "here",
    "been",
    "were",
    "than",
    "then",
    "also",
    "make",
    "made",
    "video",
    "videos",
    "channel",
    "subscribe",
    "subscribers",
    "watch",
    "watching",
    "thanks",
    "thank",
    "welcome",
    "official",
    "youtube",
    "http",
    "https",
    "www",
    "com",
    "business",
    "email",
    "contact",
    "instagram",
    "twitter",
    "discord",
    "join",
    "follow",
    "social",
    "media",
    "links",
    "link",
    "upload",
    "uploads",
    "most",
    "week",
    "weeks",
    "weekly",
    "daily",
    "every",
    "day",
    "days",
    "hello",
    "part",
    "episode",
}


class RuleError(ValueError):
    pass


def validate(field: str, operator: str, pattern: str) -> None:
    if field not in FIELDS:
        raise RuleError(f"Choose one of these fields: {', '.join(sorted(FIELDS))}")
    allowed = {"gt", "lt"} if field in NUMERIC else {"contains"} if field == "text" else {"equals"}
    if operator not in allowed:
        raise RuleError(f"The {field.replace('_', ' ')} field works with: {', '.join(sorted(allowed))}")
    if not pattern.strip():
        raise RuleError("Enter a value to match")
    if field in NUMERIC:
        try:
            float(pattern)
        except ValueError as exc:
            raise RuleError("Enter a number") from exc


@dataclass(frozen=True)
class Facts:
    """The attributes rules can test, taken from a live candidate or a stored creator."""

    text: str
    language: str
    country: str
    shorts_ratio: float
    subscribers: int
    avg_views: float
    engagement_rate: float

    @classmethod
    def of(cls, item: Candidate | Creator) -> Facts:
        if isinstance(item, Candidate):
            m = item.metrics
            return cls(
                item.text,
                item.language,
                item.channel.country,
                m.shorts_ratio,
                item.channel.subscribers,
                m.avg_views,
                m.engagement_rate,
            )
        titles = " ".join(v.title for v in item.videos)
        return cls(
            f"{item.title} {item.description} {titles}".lower(),
            item.spoken_language,
            item.country,
            item.shorts_ratio,
            item.subscribers,
            item.avg_views,
            item.engagement_rate,
        )


def contains(text: str, term: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(term.strip().lower())}(?!\w)", text) is not None


def matches(rule: AIFeedbackRule, facts: Facts) -> bool:
    value: Any = getattr(facts, rule.field, None)
    if rule.operator == "contains":
        return contains(facts.text, rule.pattern)
    if rule.operator == "equals":
        return bool(value) and str(value).lower() == rule.pattern.lower()
    if rule.operator in ("gt", "lt"):
        limit = float(rule.pattern)
        return value > limit if rule.operator == "gt" else value < limit
    return False


SOFT_POINTS = 15


def is_soft(rule: AIFeedbackRule) -> bool:
    """Takes points off instead of keeping a find out of the queue."""
    return (rule.meta or {}).get("effect") == "penalty"


def soft_points(rule: AIFeedbackRule) -> int:
    return max(1, min(60, int(rule.meta.get("points", SOFT_POINTS))))


def active(s: Session, workspace_id: int, entity_type: str) -> list[AIFeedbackRule]:
    query = select(AIFeedbackRule).filter_by(
        workspace_id=workspace_id, entity_type=entity_type, kind="filter", status="active"
    )
    return list(s.scalars(query))


def active_filters(s: Session, workspace_id: int) -> list[AIFeedbackRule]:
    return [rule for rule in active(s, workspace_id, "creator") if not is_soft(rule)]


def first_match(rules: list[AIFeedbackRule], facts: Facts) -> AIFeedbackRule | None:
    return next((rule for rule in rules if matches(rule, facts)), None)


def guidance(s: Session, workspace_id: int) -> list[str]:
    """Plain-language instructions and learned positive traits, injected into every prompt."""
    return list(
        s.scalars(
            select(AIFeedbackRule.description)
            .where(
                AIFeedbackRule.workspace_id == workspace_id,
                AIFeedbackRule.entity_type == "creator",
                AIFeedbackRule.kind.in_(("guidance", "trait")),
                AIFeedbackRule.status == "active",
            )
            .order_by(AIFeedbackRule.id)
        )
    )


# Learning --------------------------------------------------------------------


def _terms(facts: Facts) -> set[str]:
    words = [w for w in re.findall(r"[^\W\d_]{3,}", facts.text) if w not in _STOPWORDS]
    return set(words) | {f"{a} {b}" for a, b in zip(words, words[1:], strict=False)}


def _signals(event: FeedbackEvent, facts: Facts, workspace: Workspace) -> set[tuple[str, str, str]]:
    """Which testable patterns could explain this rejection."""
    found: set[tuple[str, str, str]] = set()
    if event.reason_code == "WRONG_LANGUAGE" and facts.language and facts.language not in workspace.target_languages:
        found.add(("language", "equals", facts.language))
    if event.reason_code == "WRONG_REGION" and facts.country and facts.country not in workspace.target_regions:
        found.add(("country", "equals", facts.country))
    if event.reason_code in ("BAD_PROMO_FIT", "LOW_QUALITY_OR_DEAD") and facts.shorts_ratio > 0.85:
        found.add(("shorts_ratio", "gt", "0.85"))
    if event.reason_code == "LOW_QUALITY_OR_DEAD" and 0 < facts.engagement_rate < 0.01:
        found.add(("engagement_rate", "lt", "0.01"))
    if event.reason_code in ("WRONG_NICHE", "LOW_QUALITY_OR_DEAD", "BAD_PROMO_FIT", "CUSTOM_NOTE"):
        found |= {("text", "contains", term) for term in _terms(facts)}
    return found


def describe(field: str, operator: str, pattern: str) -> str:
    if field == "text":
        return f"Skip channels that mention \u201c{pattern}\u201d"
    if field == "language":
        return f"Skip channels that speak {pattern}"
    if field == "country":
        return f"Skip channels from {pattern}"
    side = "above" if operator == "gt" else "below"
    if field in ("shorts_ratio", "engagement_rate"):
        label = {"shorts_ratio": "a Shorts share", "engagement_rate": "an engagement rate"}[field]
        return f"Skip channels with {label} {side} {float(pattern):.0%}"
    return f"Skip channels with {field.replace('_', ' ')} {side} {float(pattern):,.0f}"


def learn(s: Session, workspace: Workspace) -> list[AIFeedbackRule]:
    """Turn any pattern behind 3 or more rejections into a filter, unless approved creators share it."""
    rows = s.execute(
        select(FeedbackEvent, Creator)
        .join(Creator, Creator.id == FeedbackEvent.creator_id)
        .where(
            FeedbackEvent.workspace_id == workspace.id,
            FeedbackEvent.undone.is_(False),
            FeedbackEvent.action != "skip",
        )
        .order_by(FeedbackEvent.id.desc())
        .limit(400)
    ).all()
    rejected: Counter = Counter()
    reasons: dict[tuple, Counter] = {}
    approved: list[Facts] = []
    for event, creator in rows:
        facts = Facts.of(creator)
        if event.score > 0:
            approved.append(facts)
            continue
        for signal in _signals(event, facts, workspace):
            rejected[signal] += 1
            reasons.setdefault(signal, Counter())[event.reason_code] += 1
    known = {
        (r.field, r.operator, r.pattern): r
        for r in s.scalars(
            select(AIFeedbackRule).filter_by(workspace_id=workspace.id, kind="filter", entity_type="creator")
        )
    }
    own_words = {w for k in workspace.keywords for w in re.findall(r"\w+", k.lower())}
    created: list[AIFeedbackRule] = []
    text_added = 0
    for signal, count in sorted(rejected.items(), key=lambda kv: (-kv[1], -len(kv[0][2]))):
        if count < PROMOTE_AT:
            break
        field, operator, pattern = signal
        if signal in known:
            if known[signal].source == "learned":
                known[signal].evidence_count = count
            continue
        probe = AIFeedbackRule(field=field, operator=operator, pattern=pattern)
        if sum(matches(probe, facts) for facts in approved) * 4 > count:
            continue  # approved creators share this pattern, so it explains nothing
        if field == "text":
            words = set(pattern.split())
            redundant = any(words & set(r.pattern.split()) for r in [*created, *known.values()] if r.field == "text")
            if words <= own_words or redundant or text_added >= 3:
                continue
            text_added += 1
        auto = bool(workspace.settings.get("auto_apply_filters", False))
        rule = AIFeedbackRule(
            workspace_id=workspace.id,
            kind="filter",
            field=field,
            operator=operator,
            pattern=pattern,
            description=describe(field, operator, pattern),
            reason_code=reasons[signal].most_common(1)[0][0],
            status="active" if auto else "suggested",
            source="learned",
            evidence_count=count,
        )
        s.add(rule)
        created.append(rule)
        verb = "Applied a learned filter" if auto else "Suggested a filter"
        record(s, workspace.id, "learning", f"{verb} after {count} rejections: {rule.description}")
    if created:
        emit(s, workspace.id, "rules", {})
    return created
