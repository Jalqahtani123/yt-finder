"""Filters for entities of any type. Creators keep theirs in `learning/rules.py`; both share one table."""

from __future__ import annotations

from collections import Counter
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.events import emit
from ..db.models import AIFeedbackRule, Entity, EntityFeedback, Workspace
from ..learning.rules import PROMOTE_AT, RuleError, _terms, contains
from .schemas import KEY, PLURAL, EntityDraft

MAX_TEXT_RULES = 3


def as_draft(e: Entity) -> EntityDraft:
    return EntityDraft(
        entity_type=e.entity_type,
        external_id=e.external_id,
        title=e.title,
        subtitle=e.subtitle,
        url=e.url,
        lat=e.lat,
        lng=e.lng,
        city=e.city,
        country=e.country,
        contacts=e.contacts_json,
        attributes=e.attributes_json,
    )


def value_of(d: EntityDraft, field: str) -> Any:
    if field == "text":
        return d.text()
    if field.startswith("attr."):
        return d.attributes.get(field.removeprefix("attr."))
    if field in ("email", "phone"):
        return getattr(d.contacts, field)
    return getattr(d, field, None) if field in ("city", "country", "url") else None


def validate(field: str, operator: str, pattern: str) -> None:
    known = field in ("text", "city", "country", "url", "email", "phone")
    if not known and not (field.startswith("attr.") and KEY.fullmatch(field.removeprefix("attr."))):
        raise RuleError("Choose text, city, country, url, email, phone or one of the finder's own fields")
    if operator not in ("contains", "equals", "gt", "lt", "missing"):
        raise RuleError("Use contains, equals, gt, lt or missing")
    if operator != "missing" and not pattern.strip():
        raise RuleError("Enter a value to match")
    if operator in ("gt", "lt"):
        try:
            float(pattern)
        except ValueError as exc:
            raise RuleError("Enter a number") from exc


def matches(rule: AIFeedbackRule, d: EntityDraft) -> bool:
    value = value_of(d, rule.field)
    if rule.operator == "missing":
        return value in (None, "", [])
    if value in (None, "", []):
        return False
    options = [str(v).lower() for v in (value if isinstance(value, list) else [value])]
    wanted = rule.pattern.strip().lower()
    if rule.operator == "contains":
        return any(contains(option, wanted) for option in options)
    if rule.operator == "equals":
        return wanted in options
    try:
        number, limit = float(value), float(rule.pattern)
    except (TypeError, ValueError):
        return False
    return number > limit if rule.operator == "gt" else number < limit


def describe(entity_type: str, field: str, operator: str, pattern: str) -> str:
    many = PLURAL[entity_type]
    name = field.removeprefix("attr.").replace("_", " ")
    if operator == "missing":
        return f"Skip {many} without {'an email' if field == 'email' else f'a {name}'}"
    if field == "text":
        return f"Skip {many} that mention \u201c{pattern}\u201d"
    if field in ("city", "country") and operator == "equals":
        return f"Skip {many} in {pattern}"
    verb = {"contains": "mentions", "equals": "is", "gt": "is above", "lt": "is below"}[operator]
    readable = pattern.replace("_", " ") if operator in ("equals", "contains") else pattern
    return f"Skip {many} whose {name} {verb} {readable}"


def active(s: Session, workspace_id: int, entity_type: str) -> list[AIFeedbackRule]:
    query = select(AIFeedbackRule).filter_by(
        workspace_id=workspace_id, entity_type=entity_type, kind="filter", status="active"
    )
    return list(s.scalars(query))


def guidance(s: Session, workspace_id: int, entity_type: str) -> list[str]:
    query = select(AIFeedbackRule.description).filter_by(
        workspace_id=workspace_id, entity_type=entity_type, kind="guidance", status="active"
    )
    return list(s.scalars(query.order_by(AIFeedbackRule.id)))


def _signals(event: EntityFeedback, d: EntityDraft) -> set[tuple[str, str, str]]:
    """Which testable patterns could explain this rejection."""
    found: set[tuple[str, str, str]] = set()
    if event.reason_code == "WRONG_LOCATION":
        found |= {(f, "equals", v) for f in ("city", "country") if (v := getattr(d, f))}
    if event.reason_code == "NO_CONTACT_INFO" and not d.contacts.email:
        found.add(("email", "missing", ""))
    if event.reason_code in ("WRONG_CATEGORY", "LOW_QUALITY", "CLOSED_OR_DEAD", "CUSTOM_NOTE"):
        for key, value in d.attributes.items():
            for option in value if isinstance(value, list) else [value]:
                if isinstance(option, str) and 2 < len(option) <= 40:
                    found.add((f"attr.{key}", "equals", option.lower()))
        words = SimpleNamespace(text=f"{d.title} {d.subtitle}".lower())
        found |= {("text", "contains", term) for term in _terms(words)}
    return found


def learn(s: Session, workspace: Workspace, entity_type: str) -> list[AIFeedbackRule]:
    """Turn a pattern behind 3 or more rejections into a filter, unless approved entities share it."""
    rows = s.execute(
        select(EntityFeedback, Entity)
        .join(Entity, Entity.id == EntityFeedback.entity_id)
        .where(
            EntityFeedback.workspace_id == workspace.id,
            Entity.entity_type == entity_type,
            EntityFeedback.undone.is_(False),
            EntityFeedback.score != 0,
        )
        .order_by(EntityFeedback.id.desc())
        .limit(400)
    ).all()
    rejected: dict[tuple[str, str, str], set[int]] = {}
    reasons: dict[tuple, Counter] = {}
    approved: list[EntityDraft] = []
    for event, entity in rows:
        draft = as_draft(entity)
        if event.score > 0:
            approved.append(draft)
            continue
        for signal in _signals(event, draft):
            rejected.setdefault(signal, set()).add(entity.id)
            reasons.setdefault(signal, Counter())[event.reason_code] += 1
    known = {
        (r.field, r.operator, r.pattern): r
        for r in s.scalars(
            select(AIFeedbackRule).filter_by(workspace_id=workspace.id, kind="filter", entity_type=entity_type)
        )
    }
    created: list[AIFeedbackRule] = []
    texts = 0
    explained: set[int] = set()  # rejections an earlier rule already accounts for
    for signal in known:
        explained |= rejected.get(signal, set())
    # A field match explains more than a word, so it is considered first at the same count.
    order = sorted(rejected.items(), key=lambda kv: (-len(kv[1]), kv[0][0] == "text", -len(kv[0][2]), kv[0]))
    for signal, behind in order:
        count = len(behind)
        field, operator, pattern = signal
        if signal in known:
            if known[signal].source == "learned":
                known[signal].evidence_count = count
            continue
        if len(behind - explained) < PROMOTE_AT:
            continue
        probe = AIFeedbackRule(field=field, operator=operator, pattern=pattern)
        if sum(matches(probe, d) for d in approved) * 4 > count:
            continue
        if field == "text":
            words = set(pattern.split())
            taken = [*created, *known.values()]
            if texts >= MAX_TEXT_RULES or any(words & set(r.pattern.lower().split()) for r in taken):
                continue
            texts += 1
        auto = bool(workspace.settings.get("auto_apply_filters", False))
        rule = AIFeedbackRule(
            workspace_id=workspace.id,
            entity_type=entity_type,
            kind="filter",
            field=field,
            operator=operator,
            pattern=pattern,
            description=describe(entity_type, field, operator, pattern),
            reason_code=reasons[signal].most_common(1)[0][0],
            status="active" if auto else "suggested",
            source="learned",
            evidence_count=count,
        )
        s.add(rule)
        created.append(rule)
        explained |= behind
        verb = "Applied a learned filter" if auto else "Suggested a filter"
        record(s, workspace.id, "learning", f"{verb} after {count} rejections: {rule.description}")
    if created:
        emit(s, workspace.id, "rules", {})
    return created
