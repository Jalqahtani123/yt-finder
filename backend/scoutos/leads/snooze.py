"""Out of the queue until a better moment, at a time that makes sense where the lead is."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo, available_timezones

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import Creator, Entity
from ..outreach.windows import OPENS, zone_name

Preset = Literal["tomorrow", "three_days", "next_monday"]
LONGEST = timedelta(days=366)


def zone_for(country: str, asked_from: str = "") -> str:
    """Where the lead is. If that is not known, where the person is who asks."""
    zone = zone_name(country)
    return asked_from if zone == "UTC" and asked_from in available_timezones() else zone


def until(preset: Preset, zone: str, now: datetime | None = None) -> datetime:
    """Ten in the morning of that day there, also when the clocks change in between."""
    local = (now or utcnow()).astimezone(ZoneInfo(zone))
    days = {"tomorrow": 1, "three_days": 3, "next_monday": 7 - local.weekday()}[preset]
    day = local.date() + timedelta(days=days)
    return datetime.combine(day, time(OPENS), ZoneInfo(zone)).astimezone(UTC)


def wake_due(s: Session, now: datetime | None = None) -> int:
    """Leads whose time has come. They are back in the queue by themselves; this tells the open pages and the log."""
    now, woken = now or utcnow(), 0
    for model in (Creator, Entity):
        due = (model.status == "pending", model.snoozed_until <= now)
        found = s.execute(select(model.workspace_id, func.count(), func.min(model.title)).where(*due).group_by(model.workspace_id)).all()  # fmt: skip
        if not found:
            continue
        s.execute(update(model).where(model.snoozed_until <= now).values(snoozed_until=None))
        for workspace_id, count, title in found:
            what = title if count == 1 else f"{count} leads"
            record(s, workspace_id, "snooze", f"Back in the queue after a snooze: {what}")
            ref: dict[str, Any] = {"ref": None}
            emit(s, workspace_id, "creator.updated" if model is Creator else "entity.updated", ref)
            woken += count
    return woken
