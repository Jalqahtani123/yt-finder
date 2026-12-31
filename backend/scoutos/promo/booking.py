"""Booked promos: the tracking code, the brief and the dates that everything else hangs off."""

from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.events import emit
from ..db.models import Creator, PromoCampaign, Workspace
from ..outreach.pitch import tracking_code
from ..outreach.stages import StageError, set_stage


def clean_code(value: str) -> str:
    return re.sub(r"[^A-Z0-9_-]", "", value.upper())[:40]


def unique_code(s: Session, workspace_id: int, wanted: str) -> str:
    code, n = wanted, 1
    while s.scalar(select(PromoCampaign.id).filter_by(workspace_id=workspace_id, tracking_code=code)):
        n += 1
        code = f"{wanted}{n}"
    return code


def tracking_url(base: str, code: str) -> str:
    if not base:
        return ""
    parts = urlsplit(base)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k != "ref"] + [("ref", code)]
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), parts.fragment))


def book(s: Session, workspace: Workspace, creator: Creator, **values: Any) -> PromoCampaign:
    """Create the promo and move the creator to Booked. The brief is ready straight away."""
    if creator.status != "approved":
        raise StageError("Approve this creator first")
    code = clean_code(values.pop("tracking_code", "") or "") or tracking_code(creator)
    code = unique_code(s, workspace.id, code)
    link = values.pop("tracking_url", "") or tracking_url(workspace.product_url, code)
    promo = PromoCampaign(
        workspace_id=workspace.id,
        creator_id=creator.id,
        tracking_code=code,
        tracking_url=link,
        share_token=secrets.token_urlsafe(24),
        currency=workspace.currency,
        format=values.pop("format", None) or creator.recommended_format or "integration",
        **values,
    )
    s.add(promo)
    s.flush()
    set_stage(s, creator, "booked")
    record(s, workspace.id, "promo", f"Booked {creator.title}", "success", creator_id=creator.id)
    emit(s, workspace.id, "promos", {"promo_id": promo.id})
    return promo


def reschedule_wave(promos: list[PromoCampaign], drop_at: datetime, stagger_minutes: int) -> None:
    for index, promo in enumerate(p for p in promos if p.status == "booked"):
        promo.drop_at = drop_at + timedelta(minutes=index * stagger_minutes)
