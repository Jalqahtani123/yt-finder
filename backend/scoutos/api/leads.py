"""Notes and tags. Both work the same for a creator and for any other find."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select

from ..core.clock import iso, utcnow
from ..core.deps import Current, Reviewer, Viewer
from ..core.events import emit
from ..db.models import Creator, Entity, LeadNote, Tag
from ..leads import snooze, tags
from ..leads.notes import MAX_BODY, note_out, notes_of

router = APIRouter(prefix="/api", tags=["notes and tags"])


class LeadRef(BaseModel):
    """Exactly one of the two."""

    creator_id: int | None = None
    entity_id: int | None = None

    @model_validator(mode="after")
    def one(self) -> LeadRef:
        if (self.creator_id is None) == (self.entity_id is None):
            raise ValueError("give either creator_id or entity_id")
        return self

    def load(self, c: Current) -> Creator | Entity:
        return c.get(Creator, self.creator_id) if self.creator_id is not None else c.get(Entity, self.entity_id)  # type: ignore[arg-type]

    @property
    def column(self) -> tuple[str, int]:
        return ("creator_id", self.creator_id) if self.creator_id is not None else ("entity_id", self.entity_id)  # type: ignore[return-value]


def changed(c: Current, lead: Creator | Entity) -> None:
    """Tell every open page that this lead looks different now."""
    creator = isinstance(lead, Creator)
    emit(c.db, c.ws, "creator.updated" if creator else "entity.updated", {"creator_id": lead.id} if creator else {"ref": f"entity:{lead.id}"})  # fmt: skip


def kind_of(lead: Creator | Entity) -> str:
    return "creator" if isinstance(lead, Creator) else lead.entity_type


# Notes ----------------------------------------------------------------------------------


class NoteIn(LeadRef):
    body: str = Field("", max_length=MAX_BODY)
    pinned: bool = False


class NotePatch(BaseModel):
    body: str | None = Field(None, max_length=MAX_BODY)
    pinned: bool | None = None
    expected_version: int | None = None


@router.get("/notes")
def list_notes(c: Viewer, creator_id: int | None = None, entity_id: int | None = None) -> dict[str, Any]:
    if (creator_id is None) == (entity_id is None):
        raise HTTPException(422, "Give either creator_id or entity_id")
    LeadRef(creator_id=creator_id, entity_id=entity_id).load(c)
    return {"notes": [note_out(n) for n in notes_of(c.db, c.ws, creator_id, entity_id)]}


@router.post("/notes", status_code=201)
def add_note(body: NoteIn, c: Reviewer) -> dict[str, Any]:
    lead = body.load(c)
    note = LeadNote(workspace_id=c.ws, creator_id=body.creator_id, entity_id=body.entity_id, body=body.body,
                    pinned=body.pinned, author_user_id=c.user.id, author_name=c.user.username)  # fmt: skip
    c.db.add(note)
    c.db.flush()
    changed(c, lead)
    c.db.commit()
    return {"note": note_out(note)}


@router.patch("/notes/{note_id}")
def edit_note(note_id: int, body: NotePatch, c: Reviewer) -> dict[str, Any]:
    note = c.get(LeadNote, note_id)
    if body.expected_version is not None and body.expected_version != note.version:
        raise HTTPException(409, "Someone else changed this note in the meantime")
    if body.body is not None and body.body != note.body:
        note.body, note.version, note.updated_at = body.body, note.version + 1, utcnow()
    if body.pinned is not None:
        note.pinned = body.pinned
    changed(c, LeadRef(creator_id=note.creator_id, entity_id=note.entity_id).load(c))
    c.db.commit()
    return {"note": note_out(note)}


@router.delete("/notes/{note_id}")
def delete_note(note_id: int, c: Reviewer) -> dict[str, Any]:
    """Returns the note, so that undo can write it again."""
    note = c.get(LeadNote, note_id)
    gone = note_out(note)
    lead = LeadRef(creator_id=note.creator_id, entity_id=note.entity_id).load(c)
    c.db.delete(note)
    changed(c, lead)
    c.db.commit()
    return {"deleted": gone}


# Snooze ---------------------------------------------------------------------------------


class SnoozeIn(LeadRef):
    """A preset, or an exact time as Undo needs it. With neither, the lead is back at once."""

    preset: snooze.Preset | None = None
    until: datetime | None = None
    timezone: str = Field("", max_length=60)  # of whoever asks, in case the lead's country is unknown


@router.post("/snooze")
def snooze_lead(body: SnoozeIn, c: Reviewer) -> dict[str, Any]:
    lead = body.load(c)
    if lead.status != "pending":
        raise HTTPException(409, "Only leads that wait for a decision can be snoozed")
    zone, before = snooze.zone_for(lead.country, body.timezone), lead.snoozed_until
    until = snooze.until(body.preset, zone) if body.preset else body.until
    if until and until.tzinfo is None:
        raise HTTPException(422, "Say which time zone the time is in")
    if until and until > utcnow() + snooze.LONGEST:
        raise HTTPException(422, "A year is the longest")
    if until and until <= utcnow():
        until = None
    lead.snoozed_until = until
    c.audit("lead.snooze" if until else "lead.wake", kind_of(lead), lead.id, title=lead.title, until=iso(until), timezone=zone)  # fmt: skip
    changed(c, lead)
    c.db.commit()
    return {"until": iso(until), "timezone": zone, "before": iso(before)}


# Tags -----------------------------------------------------------------------------------


class TagIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    tone: tags.Tone = "neutral"


class TagOnLead(LeadRef):
    slug: str = Field(min_length=1, max_length=48)


@router.get("/tags")
def list_tags(c: Viewer) -> dict[str, Any]:
    return {"tags": tags.all_tags(c.db, c.ws)}


@router.post("/tags", status_code=201)
def add_tag(body: TagIn, c: Reviewer) -> dict[str, Any]:
    slug = tags.slug_of(body.name)
    if not slug:
        raise HTTPException(422, "A tag needs at least one letter or number")
    if tags.find_tag(c.db, c.ws, slug):
        raise HTTPException(409, "That tag already exists")
    if (c.db.scalar(select(func.count(Tag.id)).filter_by(workspace_id=c.ws)) or 0) >= tags.MAX_TAGS:
        raise HTTPException(409, f"There are {tags.MAX_TAGS} tags already. Delete one first")
    tag = Tag(workspace_id=c.ws, name=body.name.strip(), slug=slug, tone=body.tone)
    c.db.add(tag)
    c.audit("tag.create", "tag", slug, name=tag.name)
    c.db.commit()
    return {"tag": tags.tag_out(tag)}


@router.patch("/tags/{tag_id}")
def edit_tag(tag_id: int, body: TagIn, c: Reviewer) -> dict[str, Any]:
    tag, slug = c.get(Tag, tag_id), tags.slug_of(body.name)
    other = tags.find_tag(c.db, c.ws, slug)
    if not slug or (other and other.id != tag.id):
        raise HTTPException(409, "That tag already exists")
    tag.name, tag.slug, tag.tone = body.name.strip(), slug, body.tone
    c.db.commit()
    return {"tag": tags.tag_out(tag)}


@router.delete("/tags/{tag_id}", status_code=204)
def delete_tag(tag_id: int, c: Reviewer) -> None:
    tag = c.get(Tag, tag_id)
    c.audit("tag.delete", "tag", tag.slug, name=tag.name)
    c.db.delete(tag)
    c.db.commit()


def _tag(c: Current, slug: str) -> Tag:
    tag = tags.find_tag(c.db, c.ws, slug)
    if not tag:
        raise HTTPException(404, "That tag does not exist any more")
    return tag


@router.post("/tags/put", status_code=204)
def put_tag(body: TagOnLead, c: Reviewer) -> None:
    lead, tag = body.load(c), _tag(c, body.slug)
    if tags.put(c.db, tag, *body.column):
        c.audit("lead.tag", kind_of(lead), lead.id, tag=tag.name)
        changed(c, lead)
    c.db.commit()


@router.post("/tags/drop", status_code=204)
def drop_tag(body: TagOnLead, c: Reviewer) -> None:
    lead, tag = body.load(c), _tag(c, body.slug)
    if tags.drop(c.db, tag, *body.column):
        c.audit("lead.untag", kind_of(lead), lead.id, tag=tag.name)
        changed(c, lead)
    c.db.commit()
