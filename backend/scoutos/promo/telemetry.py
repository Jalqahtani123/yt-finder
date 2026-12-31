"""Accepts signups, retention and revenue from any server, shop or app."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from ..core.clock import utcnow
from ..core.crypto import Crypto
from ..db.models import PromoCampaign, TelemetryEvent, Workspace

EventType = Literal["signup", "retained_d1", "retained_d7", "revenue"]


class EventIn(BaseModel):
    event: EventType
    code: str = Field(min_length=1, max_length=200, description="Tracking code, or the subdomain that was joined")
    user_id: str = Field("", max_length=200, description="Any stable ID. Only a keyed hash is stored.")
    event_id: str = Field("", max_length=80, description="Repeats with the same ID are ignored. Required for revenue.")
    value: float = Field(0, ge=0, le=1_000_000_000)
    currency: str = Field("", pattern=r"^([A-Za-z]{3})?$")
    occurred_at: datetime | None = None

    @field_validator("occurred_at")
    @classmethod
    def _aware(cls, value: datetime | None) -> datetime | None:
        if value and value.tzinfo is None:
            raise ValueError("include a time zone, for example 2026-05-01T12:00:00Z")
        return value

    @model_validator(mode="after")
    def _identified(self) -> EventIn:
        if self.event == "revenue" and not self.event_id:
            raise ValueError("revenue needs an event_id, so a retry is not counted twice")
        if self.event != "revenue" and not self.user_id:
            raise ValueError(f"{self.event} needs a user_id")
        return self


def match(s: Session, workspace_id: int, code: str) -> tuple[str, int | None]:
    """`ALEX`, `alex` and `alex.play.example.com` all reach the promo whose code is ALEX."""
    host = code.strip().upper().split(":")[0]
    for candidate in dict.fromkeys((host, host.split(".")[0])):
        found = s.scalar(select(PromoCampaign.id).filter_by(workspace_id=workspace_id, tracking_code=candidate))
        if found:
            return candidate, found
    return host[:60], None


def ingest(s: Session, crypto: Crypto, workspace: Workspace, events: list[EventIn]) -> dict[str, int]:
    now, stored, matched = utcnow(), 0, 0
    for e in events:
        code, promo_id = match(s, workspace.id, e.code)
        user = crypto.digest(f"{workspace.id}:{e.user_id}") if e.user_id else ""
        # Without an ID, one person counts once per kind of event and code.
        event_id = e.event_id or hashlib.sha256(f"{e.event}|{code}|{user}".encode()).hexdigest()
        values: dict[str, Any] = {
            "workspace_id": workspace.id,
            "promo_id": promo_id,
            "tracking_code": code,
            "event_type": e.event,
            "event_id": event_id,
            "user_hash": user,
            "value": e.value,
            "currency": (e.currency or workspace.currency).upper() if e.event == "revenue" else "",
            "occurred_at": min(e.occurred_at or now, now + timedelta(minutes=5)),
            "created_at": now,
        }
        stored += s.execute(insert(TelemetryEvent).values(**values).on_conflict_do_nothing()).rowcount
        matched += promo_id is not None
    return {"received": len(events), "stored": stored, "matched": matched}


def adopt(s: Session, promo: PromoCampaign) -> None:
    """Attach events that arrived before the promo was booked under their code."""
    s.execute(
        update(TelemetryEvent)
        .where(
            TelemetryEvent.workspace_id == promo.workspace_id,
            TelemetryEvent.promo_id.is_(None),
            TelemetryEvent.tracking_code == promo.tracking_code,
        )
        .values(promo_id=promo.id)
    )
