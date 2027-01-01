"""Short labels people put on leads. Their colours are the calm tints every theme already has."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db.models import EntityTag, Tag

Tone = Literal["neutral", "accent", "positive", "warning", "danger", "info"]
MAX_TAGS = 200


def slug_of(name: str) -> str:
    """ "Needs Re-check" and "needs re-check" are one tag. Letters of every alphabet are kept."""
    plain = unicodedata.normalize("NFKC", name).strip().lower()
    return re.sub(r"[^\w]+", "-", plain).strip("-_")[:48]


def tag_out(tag: Tag, count: int = 0) -> dict[str, Any]:
    return {"id": tag.id, "name": tag.name, "slug": tag.slug, "tone": tag.tone, "count": count}


def all_tags(s: Session, workspace_id: int) -> list[dict[str, Any]]:
    used = select(EntityTag.tag_id, func.count().label("n")).group_by(EntityTag.tag_id).subquery()
    rows = s.execute(
        select(Tag, func.coalesce(used.c.n, 0))
        .outerjoin(used, used.c.tag_id == Tag.id)
        .where(Tag.workspace_id == workspace_id)
        .order_by(Tag.name)
    )
    return [tag_out(tag, count) for tag, count in rows]


def find_tag(s: Session, workspace_id: int, slug: str) -> Tag | None:
    return s.scalar(select(Tag).filter_by(workspace_id=workspace_id, slug=slug))


def put(s: Session, tag: Tag, column: str, lead_id: int) -> bool:
    """Add a tag to a lead. False if it was there already."""
    if s.scalar(select(EntityTag.id).filter_by(tag_id=tag.id, **{column: lead_id})):
        return False
    s.add(EntityTag(tag_id=tag.id, **{column: lead_id}))
    return True


def drop(s: Session, tag: Tag, column: str, lead_id: int) -> bool:
    row = s.scalar(select(EntityTag).filter_by(tag_id=tag.id, **{column: lead_id}))
    if row:
        s.delete(row)
    return row is not None
