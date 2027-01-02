"""Find creators, other leads, notes and drafts by any of their words.

Words are looked up in the full-text index, as the start of a word. Addresses, symbols and single letters are not words
to the index, so those are looked up as a piece of text instead. So is everything, where SQLite has no full text search.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import ColumnElement, Select, String, bindparam, case, func, literal_column, or_, select, text
from sqlalchemy.orm import Session

from ..core.clock import iso
from ..db import search_index
from ..db.models import IS_CREATOR, Creator, Entity, EntityTag, LeadNote, OutreachMessage, Tag

KINDS = ("creator", "entity", "note", "draft")
WORD = re.compile(r"\w+")
DRAFTS = ("draft", "failed", "queued")
Hit = dict[str, Any]


def phrase(typed: str) -> str | None:
    """A query for the index, in which nothing that was typed can act as an operator. None if it holds no whole words."""
    words = WORD.findall(typed)
    if not words or max(map(len, words)) < 2 or re.search(r"[^\w\s'’-]", typed):
        return None
    return " ".join(f'"{word}"*' for word in words[:8])


def like(typed: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", typed) + "%"


def _has(column: Any, typed: str) -> ColumnElement[bool]:
    return column.cast(String).like(like(typed), escape="\\")


def snippet(body: str, typed: str, around: int = 70) -> str:
    """The piece of a longer text where the words are."""
    flat = re.sub(r"\s+", " ", body).strip()
    low = flat.lower()
    at = min((i for word in [typed.lower(), *WORD.findall(typed.lower())] if (i := low.find(word)) >= 0), default=0)
    start = max(0, at - around // 2)
    cut = flat[start : start + 2 * around]
    return f"{'…' if start else ''}{cut}{'…' if start + 2 * around < len(flat) else ''}"


class _Search:
    def __init__(self, s: Session, workspace_id: int, typed: str, limit: int) -> None:
        self.s, self.ws, self.typed, self.limit = s, workspace_id, typed, limit
        self.query = phrase(typed) if search_index.ready(s.connection()) else None

    def rows(self, model: Any, wanted: Select[Any], columns: list[Any]) -> list[Any]:
        """The best matches in one table, best first."""
        if self.query is None:
            first = case((func.lower(columns[0]).startswith(self.typed.lower(), autoescape=True), 0), else_=1)
            found = wanted.where(or_(*(_has(column, self.typed) for column in columns)))
            return list(self.s.execute(found.order_by(first, model.id.desc()).limit(self.limit)))
        index = f"{model.__tablename__}_fts"
        hits = (
            text(f"SELECT rowid AS id, bm25({index}) AS rank FROM {index} WHERE {index} MATCH :query")
            .bindparams(bindparam("query", self.query))
            .columns(literal_column("id"), literal_column("rank"))
            .subquery("hits")
        )
        found = wanted.join(hits, model.id == hits.c.id).order_by(hits.c.rank)
        return list(self.s.execute(found.limit(self.limit)))

    def tagged(self, model: Any, wanted: Select[Any]) -> list[Any]:
        column = EntityTag.creator_id if model is Creator else EntityTag.entity_id
        mine = (
            select(column)
            .join(Tag, Tag.id == EntityTag.tag_id)
            .where(Tag.workspace_id == self.ws, _has(Tag.name, self.typed))
        )
        return list(self.s.execute(wanted.where(model.id.in_(mine)).order_by(model.ai_score.desc()).limit(self.limit)))

    def ordered(self, *lists: list[Any]) -> list[Any]:
        """Each row once. A name that starts with what was typed beats any other match."""
        seen = {row[0].id: row for rows in reversed(lists) for row in rows}
        order = list(dict.fromkeys(row[0].id for rows in lists for row in rows))
        typed = self.typed.lower()
        return sorted((seen[i] for i in order), key=lambda row: not row[0].title.lower().startswith(typed))[
            : self.limit
        ]

    def creators(self) -> list[Hit]:
        wanted = select(Creator).where(Creator.workspace_id == self.ws, IS_CREATOR, Creator.status != "filtered")
        columns = [Creator.title, Creator.handle, Creator.email]
        found = self.ordered(self.rows(Creator, wanted, columns), self.tagged(Creator, wanted))
        return [
            {"kind": "creator", "id": c.id, "ref": f"creator:{c.id}", "title": c.title, "subtitle": c.handle,
             "detail": c.email, "entity_type": "creator", "score": c.ai_score, "status": c.status, "mapped": False}
            for (c,) in found
        ]  # fmt: skip

    def entities(self) -> list[Hit]:
        wanted = select(Entity).where(Entity.workspace_id == self.ws, Entity.status != "filtered")
        email, address = Entity.contacts_json["email"].as_string(), Entity.attributes_json["address"].as_string()
        columns = [Entity.title, Entity.subtitle, Entity.city]
        by_word = self.rows(Entity, wanted, columns)
        more: list[Any] = []
        if len(by_word) < self.limit:  # their address, email and website are not in the index
            piece = or_(_has(email, self.typed), _has(address, self.typed), _has(Entity.url, self.typed))
            more = list(self.s.execute(wanted.where(piece).order_by(Entity.ai_score.desc()).limit(self.limit)))
        return [
            {"kind": "entity", "id": e.id, "ref": f"entity:{e.id}", "title": e.title,
             "subtitle": ", ".join(filter(None, (e.subtitle, e.city))),
             "detail": (e.contacts_json or {}).get("email") or (e.attributes_json or {}).get("address") or e.url,
             "entity_type": e.entity_type, "score": e.ai_score, "status": e.status, "mapped": e.lat is not None}
            for (e,) in self.ordered(by_word, more, self.tagged(Entity, wanted))
        ]  # fmt: skip

    def notes(self) -> list[Hit]:
        wanted = (
            select(LeadNote, func.coalesce(Creator.title, Entity.title), func.coalesce(Entity.entity_type, "creator"))
            .outerjoin(Creator, Creator.id == LeadNote.creator_id)
            .outerjoin(Entity, Entity.id == LeadNote.entity_id)
            .where(LeadNote.workspace_id == self.ws)
        )
        return [
            {"kind": "note", "id": n.id, "title": title, "subtitle": snippet(n.body, self.typed), "detail": "",
             "ref": f"creator:{n.creator_id}" if n.creator_id else f"entity:{n.entity_id}", "entity_type": kind,
             "score": None, "status": "pinned" if n.pinned else "", "mapped": False, "at": iso(n.updated_at)}
            for n, title, kind in self.rows(LeadNote, wanted, [LeadNote.body])
        ]  # fmt: skip

    def drafts(self) -> list[Hit]:
        wanted = (
            select(OutreachMessage, Creator.title)
            .join(Creator, Creator.id == OutreachMessage.creator_id)
            .where(
                OutreachMessage.workspace_id == self.ws,
                OutreachMessage.direction == "out",
                OutreachMessage.status.in_(DRAFTS),
            )
        )
        columns = [OutreachMessage.subject, OutreachMessage.body]
        return [
            {"kind": "draft", "id": m.id, "ref": f"creator:{m.creator_id}", "title": m.subject or title,
             "subtitle": title, "detail": snippet(m.body, self.typed), "entity_type": "creator", "score": None,
             "status": m.status, "mapped": False, "at": iso(m.created_at)}
            for m, title in self.rows(OutreachMessage, wanted, columns)
        ]  # fmt: skip


def search(s: Session, workspace_id: int, typed: str, kinds: list[str], limit: int = 20) -> dict[str, Any]:
    """The results of each kind, and whether the index or a plain comparison found them."""
    typed, groups = typed.strip(), {"creator": "creators", "entity": "entities", "note": "notes", "draft": "drafts"}
    nothing: dict[str, Any] = {name: [] for name in groups.values()}
    if not typed:
        return nothing | {"engine": "like"}
    if len(typed) == 1:  # almost every longer text holds any one letter
        kinds = [kind for kind in kinds if kind in ("creator", "entity")]
    look = _Search(s, workspace_id, typed, limit)
    each = {"creator": look.creators, "entity": look.entities, "note": look.notes, "draft": look.drafts}
    found = {groups[kind]: each[kind]() for kind in KINDS if kind in kinds}
    return nothing | found | {"engine": "like" if look.query is None else "fts5"}
