"""Known? Blocked? Filtered? Then score and store. Every finder's results pass through here."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.activity import record
from ..core.events import Event, emit
from ..db.models import AIFeedbackRule, Entity, Workspace
from ..discovery.fraud import Fingerprint, match
from ..learning.rules import contains
from . import rules, scoring
from .schemas import EntityDraft, fingerprint, own_host

DEFAULT_MIN_SCORE = 30
Scorer = Callable[[list[EntityDraft]], list[tuple[int, str, str] | None]]


@dataclass
class Tally:
    seen: int = 0
    queued: int = 0
    filtered: int = 0
    duplicates: int = 0
    invalid: int = 0
    updated: int = 0


def pin(e: Any, status: str, ref: str) -> dict[str, Any]:
    """The little a map or list needs to show something at once."""
    return {
        "ref": ref,
        "id": getattr(e, "id", None),
        "entity_type": e.entity_type,
        "title": e.title,
        "lat": e.lat,
        "lng": e.lng,
        "status": status,
        "score": getattr(e, "ai_score", None),
    }


def prints(d: EntityDraft) -> list[Fingerprint]:
    found = [Fingerprint("fingerprint", fingerprint(d))]
    if d.contacts.email:
        found.append(Fingerprint("email", d.contacts.email))
    if d.contacts.phone:
        found.append(Fingerprint("phone", re.sub(r"\D", "", d.contacts.phone)))
    if d.contacts.discord:
        found.append(Fingerprint("discord", d.contacts.discord.lower()))
    if host := own_host(d.url):
        found.append(Fingerprint("domain", host))
    return found


class Ingest:
    """One finder run's results. Call `add` for each draft and `flush` at the end."""

    def __init__(
        self,
        ctx: AppContext,
        workspace: Workspace,
        source: str,
        goal: str = "",
        run_id: int | None = None,
        scorer: Scorer | None = None,
    ) -> None:
        self.ctx, self.workspace, self.source, self.goal = ctx, workspace, source, goal
        self.run_id, self.scorer = run_id, scorer
        self.tally = Tally()
        self.llm = ctx.llm(workspace)
        self._waiting: list[EntityDraft] = []
        self._batch: set[str] = set()
        self._warned = False

    def scanning(self, d: EntityDraft, key: str) -> None:
        self.ctx.bus.publish(Event("entity.scanning", self.workspace.id, pin(d, "scanning", f"scan:{key}")))

    def add(self, d: EntityDraft) -> None:
        self.tally.seen += 1
        key = fingerprint(d)
        if key in self._batch:
            self.tally.duplicates += 1
            return
        with self.ctx.db.session() as s:
            if self._known(s, d, key):
                return
            if reason := self._blocked(s, d):
                self._store(s, d, "filtered", scoring.Scored(0, "", "rules"), *reason)
                self.tally.filtered += 1
                return
        self._batch.add(key)
        self.scanning(d, key)
        self._waiting.append(d)
        if len(self._waiting) >= scoring.BATCH:
            self.flush()

    def _known(self, s: Session, d: EntityDraft, key: str) -> bool:
        """Seen before: fill gaps in what we have, and never put a decided entity back in the queue."""
        same_id = select(Entity).filter_by(
            workspace_id=self.workspace.id, entity_type=d.entity_type, source_plugin=self.source,
            external_id=d.external_id,
        )  # fmt: skip
        same_thing = select(Entity).filter_by(
            workspace_id=self.workspace.id, entity_type=d.entity_type, fingerprint=key
        )
        row = s.scalar(same_id) or s.scalar(same_thing.order_by(Entity.id).limit(1))
        if not row:
            return False
        self.tally.duplicates += 1
        if fill_gaps(row, d):
            self.tally.updated += 1
            emit(s, self.workspace.id, "entity.updated", {"ref": f"entity:{row.id}"})
        return True

    def _blocked(self, s: Session, d: EntityDraft) -> tuple[str, AIFeedbackRule | None] | None:
        if banned := match(s, self.workspace.id, prints(d)):
            why = f": {banned.reason}" if banned.reason else ""
            return f"Matches a blacklisted {banned.kind}{why}", None
        for rule in rules.active(s, self.workspace.id, d.entity_type):
            if not rules.is_soft(rule) and rules.matches(rule, d):
                rule.hits += 1
                return rule.description, rule
        text = d.text()
        term = next((k for k in self.workspace.exclude_keywords if contains(text, k)), None)
        return (f"Mentions the excluded phrase \u201c{term}\u201d", None) if term else None

    def _store(
        self,
        s: Session,
        d: EntityDraft,
        status: str,
        verdict: scoring.Scored,
        reason: str = "",
        rule: AIFeedbackRule | None = None,
    ) -> Entity:
        row = Entity(
            workspace_id=self.workspace.id,
            source_plugin=self.source,
            run_id=self.run_id,
            status=status,
            ai_score=verdict.score,
            ai_reason=verdict.reason,
            scored_by=verdict.by,
            score_parts=verdict.parts or None,
            filtered_reason=reason,
            filtered_rule_id=rule.id if rule else None,
            fingerprint=fingerprint(d),
            contacts_json=d.contacts.model_dump(),
            attributes_json=d.attributes,
            **d.model_dump(include=set(PLAIN)),
        )
        s.add(row)
        s.flush()
        return row

    def flush(self) -> None:
        drafts, self._waiting = self._waiting, []
        if not drafts:
            return
        with self.ctx.db.session() as s:
            past = {t: scoring.taste(s, self.workspace.id, t) for t in {d.entity_type for d in drafts}}
        verdicts: list[tuple[int, str, str] | None] = self.scorer(drafts) if self.scorer else [None] * len(drafts)
        for kind, history in past.items():  # no transaction is open while the AI answers
            todo = [i for i, d in enumerate(drafts) if d.entity_type == kind and verdicts[i] is None]
            if not todo:
                continue
            scored, problem = scoring.score(self.llm, [drafts[i] for i in todo], self.workspace, self.goal, history)
            for i, verdict in zip(todo, scored, strict=True):
                verdicts[i] = verdict
            if problem and not self._warned:
                self._warned = True
                with self.ctx.db.session() as s:
                    message = f"AI scoring failed, so rules scored this batch. {problem}"
                    record(s, self.workspace.id, "engine", message, "warning")
        minimum = int(self.workspace.settings.get("min_entity_score", DEFAULT_MIN_SCORE))
        for d, given in zip(drafts, verdicts, strict=True):
            assert given
            try:
                with self.ctx.db.session() as s:
                    soft = [r for r in rules.active(s, self.workspace.id, d.entity_type) if rules.is_soft(r)]
                    verdict = scoring.take_points(scoring.Scored(*given), d, soft)
                    low = verdict.score < minimum
                    reason = f"Scored {verdict.score}, below the queue minimum of {minimum}" if low else ""
                    row = self._store(s, d, "filtered" if low else "pending", verdict, reason)
                    done = f"scan:{row.fingerprint}"
                    emit(s, self.workspace.id, "entity.found", pin(row, row.status, f"entity:{row.id}") | {"was": done})
            except IntegrityError:  # another run stored the same thing a moment ago
                self.tally.duplicates += 1
                continue
            if low:
                self.tally.filtered += 1
            else:
                self.tally.queued += 1

    def run(self, drafts: Iterable[EntityDraft]) -> Tally:
        for d in drafts:
            self.add(d)
        self.flush()
        return self.tally


PLAIN = ("entity_type", "external_id", "title", "subtitle", "url", "lat", "lng", "city", "country")


def fill_gaps(row: Entity, d: EntityDraft, refresh: bool = False) -> bool:
    """Add what is missing. With `refresh` (enrichment a person asked for), attributes are also updated."""
    changed = False
    for name in ("subtitle", "url", "lat", "lng", "city", "country"):
        if getattr(row, name) in (None, "") and getattr(d, name) not in (None, ""):
            setattr(row, name, getattr(d, name))
            changed = True
    old, new = dict(row.contacts_json), d.contacts.model_dump()
    merged = {k: old.get(k) or new[k] for k in ("email", "phone", "discord")}
    merged["socials"] = {**new["socials"], **(old.get("socials") or {})}
    attributes = {**row.attributes_json, **d.attributes} if refresh else {**d.attributes, **row.attributes_json}
    if merged != old:
        row.contacts_json, changed = merged, True
    if attributes != row.attributes_json:
        row.attributes_json, changed = attributes, True
    return changed
