"""The pipeline a creator moves through after approval."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..core.activity import record
from ..core.events import emit
from ..db.models import Creator

STAGES = ("approved", "drafted", "contacted", "replied", "booked", "declined")


class StageError(ValueError):
    pass


def set_stage(s: Session, creator: Creator, stage: str) -> None:
    if creator.status != "approved":
        raise StageError("Approve this creator first")
    if stage not in STAGES:
        raise StageError("Unknown stage")
    if creator.stage == stage:
        return
    creator.stage = stage
    record(s, creator.workspace_id, "stage", f"{creator.title} moved to {stage.capitalize()}", creator_id=creator.id)
    emit(s, creator.workspace_id, "creator.stage", {"creator_id": creator.id, "stage": stage})


def advance(s: Session, creator: Creator, stage: str) -> None:
    """Move forward only: a late event never drags a booked creator back to Contacted."""
    order = STAGES.index
    if creator.stage != "declined" and order(stage) > order(creator.stage or "approved"):
        set_stage(s, creator, stage)
