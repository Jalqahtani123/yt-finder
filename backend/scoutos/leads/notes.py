"""Plain-text notes about a lead. No formatting, so nothing in them can ever run."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.clock import iso
from ..db.models import LeadNote

MAX_BODY = 20_000


def note_out(n: LeadNote) -> dict[str, Any]:
    fields = ("id", "creator_id", "entity_id", "author_name", "body", "pinned", "version")
    return {f: getattr(n, f) for f in fields} | {"created_at": iso(n.created_at), "updated_at": iso(n.updated_at)}


def notes_of(s: Session, workspace_id: int, creator_id: int | None, entity_id: int | None) -> list[LeadNote]:
    query = select(LeadNote).filter_by(workspace_id=workspace_id, creator_id=creator_id, entity_id=entity_id)
    return list(s.scalars(query.order_by(LeadNote.pinned.desc(), LeadNote.updated_at.desc(), LeadNote.id.desc())))
