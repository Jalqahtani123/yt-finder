"""Draft a pitch from a template, personalised by the AI when one is connected."""

from __future__ import annotations

import json
import re

from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from ..agents.prompts import UNTRUSTED, _clean
from ..context import AppContext
from ..core.activity import record
from ..db.models import CONTACT_PLATFORM, Creator, Entity, OutreachMessage, PitchTemplate, PromoCampaign, Workspace
from ..llm.base import LLMError, LLMRequest, complete_json
from ..presets.loader import GENERAL_TEMPLATE
from . import ab
from .stages import advance

FORMATS = {"shorts": "Shorts", "dedicated": "dedicated", "integration": "integrated"}
PLACEHOLDERS = (
    "creator_name", "hook", "product_name", "product_pitch", "product_url", "format", "tracking_code", "sender_name",
    "subject",
)  # fmt: skip

SYSTEM = f"""You write short sponsorship emails to video creators.
Rewrite the draft so it reads as if one person wrote it to this one creator. Keep the draft's offer, question, tracking
code and sign-off. Keep it under 130 words, in plain language, in the language of the draft. Mention one real video or
moment from the data. Do not flatter, exaggerate, invent numbers, promise a price, or mention AI.
{UNTRUSTED}"""

GENERAL_SYSTEM = f"""You write short first emails to businesses, venues and other organisations.
Rewrite the draft so it reads as if one person wrote it to this one recipient. Keep the draft's offer, question and
sign-off. Keep it under 110 words, in plain language, in the language of the draft. Mention one true, relevant fact from
the data. Do not flatter, exaggerate, invent facts, promise a price, or mention AI, scores or how they were found.
{UNTRUSTED}"""


class PitchError(ValueError):
    """Safe to show."""


class Pitch(BaseModel):
    subject: str = Field(min_length=3, max_length=200)
    body: str = Field(min_length=40, max_length=5000)


def tracking_code(creator: Creator) -> str:
    code = re.sub(r"[^A-Z0-9]", "", (creator.handle or creator.title).upper())[:14]
    return code or f"C{creator.id}"


def render(text: str, creator: Creator, workspace: Workspace, code: str = "", subject: str = "") -> str:
    values = {
        "creator_name": creator.title,
        "hook": creator.pitch_hook,
        "product_name": workspace.product_name or workspace.name,
        "product_pitch": workspace.product_pitch,
        "product_url": workspace.product_url,
        "format": FORMATS.get(creator.recommended_format, "sponsored"),
        "tracking_code": code or tracking_code(creator),
        "sender_name": workspace.sender_name or workspace.product_name or workspace.name,
        "subject": subject.removeprefix("Re: "),
    }
    filled = re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: values.get(m.group(1), m.group(0)), text)
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", filled)).strip()


def unknown_placeholders(*texts: str) -> list[str]:
    used = {m for t in texts for m in re.findall(r"\{\{\s*(\w+)\s*\}\}", t)}
    return sorted(used - set(PLACEHOLDERS))


def create_draft(ctx: AppContext, workspace: Workspace, creator_id: int, template_id: int | None = None) -> int:
    """Write or replace this creator's first-contact draft. Nothing is sent. Returns the message ID."""
    simulate = ctx.settings.dry_run or workspace.is_demo  # a rehearsal does not block the real email
    with ctx.db.session() as s:
        creator = s.get(Creator, creator_id)
        if not creator or creator.workspace_id != workspace.id:
            raise PitchError("Creator not found")
        if creator.status != "approved":
            raise PitchError("Approve this creator first")
        if s.scalar(
            select(OutreachMessage.id)
            .where(
                OutreachMessage.creator_id == creator_id,
                OutreachMessage.direction == "out",
                OutreachMessage.status.in_(("queued", "sending", "sent", *(("simulated",) if simulate else ()))),
            )
            .limit(1)
        ):
            raise PitchError("This creator already has a pitch on its way")
        is_creator = creator.platform != CONTACT_PLATFORM
        kind = "initial" if is_creator else "general"
        template = s.get(PitchTemplate, template_id) if template_id else ab.choose(s, workspace.id, kind)
        if not template and not is_creator:  # workspaces made before this kind of template existed
            template = PitchTemplate(workspace_id=workspace.id, **GENERAL_TEMPLATE)
            s.add(template)
            s.flush()
        if not template or template.workspace_id != workspace.id:
            raise PitchError("Add an active pitch template first")
        promo = s.scalar(select(PromoCampaign).filter_by(creator_id=creator_id).limit(1))
        code = promo.tracking_code if promo else tracking_code(creator)
        subject, body = (render(t, creator, workspace, code) for t in (template.subject, template.body))
        titles = "; ".join(v.title for v in creator.videos[:6])
        moment = (creator.speech or {}).get("moment") or {}
        entity = None if is_creator else s.scalar(select(Entity).filter_by(contact_id=creator_id).limit(1))
        chosen = template.id
    problem = ""
    if provider := ctx.llm(workspace):
        data = f"Name: {creator.title}\nRecent videos: {titles}"
        if moment.get("quote"):
            data += f"\nSaid in \u201c{moment.get('title', '')}\u201d: \u201c{moment['quote']}\u201d"
        if entity:
            where = ", ".join(filter(None, (entity.subtitle, entity.city, entity.country)))
            data = f"Name: {entity.title}\n{where}\nWebsite: {entity.url}\nFacts: {json.dumps(entity.attributes_json)}"
        closing = f"The tracking code is {code}." if is_creator else "There is no tracking code."
        prompt = (
            f"<channel_data>\n{_clean(data, 3000)}\n</channel_data>\n\n"
            f"<draft>\nSubject: {_clean(subject, 300)}\n\n{_clean(body, 5000)}\n</draft>\n\n{closing}"
        )
        try:
            pitch, _ = complete_json(provider, LLMRequest(SYSTEM if is_creator else GENERAL_SYSTEM, prompt), Pitch)
            subject, body = pitch.subject.replace("\n", " ").strip(), pitch.body.strip()
        except LLMError as exc:
            problem = str(exc)
    with ctx.db.session() as s:
        creator = s.get_one(Creator, creator_id)
        s.execute(
            delete(OutreachMessage).where(
                OutreachMessage.creator_id == creator_id, OutreachMessage.status.in_(("draft", "cancelled"))
            )
        )
        message = OutreachMessage(
            workspace_id=workspace.id,
            creator_id=creator_id,
            template_id=chosen,
            to_email=creator.email,
            subject=subject[:300],
            body=body,
            status="draft",
        )
        s.add(message)
        advance(s, creator, "drafted")
        note = f"Drafted a pitch for {creator.title}"
        if problem:
            note += f" from the template, because the AI could not. {problem}"
        record(s, workspace.id, "pitch", note, "warning" if problem else "info", creator_id=creator_id)
        s.flush()
        return message.id
