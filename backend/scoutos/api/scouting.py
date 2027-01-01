"""Campaigns, competitors, the fraud blacklist and the creator network."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select

from ..core.clock import iso
from ..core.deps import Admin, Reviewer, Viewer
from ..core.undo import Recent, fields
from ..db.models import Campaign, Competitor, Creator, FraudEntry, PromoCampaign
from ..db.models import Query as SearchQuery
from ..discovery import fraud
from ..discovery.competitors import scan
from ..discovery.engine import EngineError
from ..discovery.graph import network
from ..presets.loader import add_queries

router = APIRouter(prefix="/api", tags=["campaigns and competitors"])


def _clean(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values if v.strip()))


# Campaigns -------------------------------------------------------------------------


class CampaignIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=1000)
    keywords: list[str] = Field(default_factory=list, max_length=40)
    regions: list[str] = Field(default_factory=list, max_length=10)
    languages: list[str] = Field(default_factory=list, max_length=5)
    budget: float = Field(0, ge=0, le=100_000_000)
    status: Literal["active", "paused", "ended"] = "active"
    starts_on: date | None = None
    ends_on: date | None = None

    _strip = field_validator("keywords", "regions", "languages")(_clean)


def _campaign(c: Viewer, row: Campaign) -> dict[str, Any]:
    fields = ("id", "name", "description", "keywords", "regions", "languages", "budget", "status")
    spent, booked = c.db.execute(
        select(func.coalesce(func.sum(PromoCampaign.price), 0), func.count()).where(
            PromoCampaign.campaign_id == row.id, PromoCampaign.status != "cancelled"
        )
    ).one()
    found, approved = c.db.execute(
        select(func.count(), func.count().filter(Creator.status == "approved")).where(Creator.campaign_id == row.id)
    ).one()
    searches = c.db.scalar(select(func.count(SearchQuery.id)).where(SearchQuery.campaign_id == row.id))
    return {f: getattr(row, f) for f in fields} | {
        "starts_on": row.starts_on.isoformat() if row.starts_on else None,
        "ends_on": row.ends_on.isoformat() if row.ends_on else None,
        "spent": spent,
        "booked": booked,
        "found": found,
        "approved": approved,
        "searches": searches,
    }


@router.get("/campaigns")
def campaigns(c: Viewer) -> list[dict[str, Any]]:
    rows = c.db.scalars(select(Campaign).where(Campaign.workspace_id == c.ws).order_by(Campaign.id.desc()))
    return [_campaign(c, r) for r in rows]


def _write_campaign(c: Reviewer, row: Campaign, body: CampaignIn) -> dict[str, Any]:
    if body.starts_on and body.ends_on and body.ends_on < body.starts_on:
        raise HTTPException(422, "The end date is before the start date")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    c.db.flush()
    add_queries(c.db, c.workspace, body.keywords, "campaign", row.id, body.regions or None, body.languages or None)
    return _campaign(c, row)


@router.post("/campaigns", status_code=201)
def create_campaign(body: CampaignIn, c: Reviewer) -> dict[str, Any]:
    row = Campaign(workspace_id=c.ws, name=body.name)
    c.db.add(row)
    result = _write_campaign(c, row, body)
    c.audit("campaign.create", "campaign", row.id, name=row.name)
    c.db.commit()
    return result


@router.put("/campaigns/{campaign_id}")
def edit_campaign(campaign_id: int, body: CampaignIn, c: Reviewer) -> dict[str, Any]:
    result = _write_campaign(c, c.get(Campaign, campaign_id), body)
    c.audit("campaign.update", "campaign", campaign_id)
    c.db.commit()
    return result


@router.delete("/campaigns/{campaign_id}", status_code=204)
def delete_campaign(campaign_id: int, c: Reviewer) -> None:
    row = c.get(Campaign, campaign_id)
    c.audit("campaign.delete", "campaign", campaign_id, name=row.name)
    c.db.delete(row)
    c.db.commit()


# Competitors -----------------------------------------------------------------------


class CompetitorIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    domains: list[str] = Field(default_factory=list, max_length=10)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    notes: str = Field("", max_length=1000)
    active: bool = True

    @field_validator("domains")
    @classmethod
    def _domains(cls, values: list[str]) -> list[str]:
        cleaned = [fraud.normalise("domain", v if "://" in v else f"https://{v}") for v in _clean(values)]
        if any("." not in d for d in cleaned):
            raise ValueError("Enter each domain like rival.com")
        return cleaned

    _strip = field_validator("keywords")(_clean)


def _competitor(c: Viewer, row: Competitor) -> dict[str, Any]:
    fields = ("id", "name", "domains", "keywords", "notes", "active")
    matches = c.db.scalars(
        select(Creator)
        .where(Creator.competitor_id == row.id, Creator.status.in_(("pending", "approved")))
        .order_by(Creator.promo_score.desc())
    ).all()
    return {f: getattr(row, f) for f in fields} | {
        "last_scanned_at": iso(row.last_scanned_at),
        "matches": len(matches),
        "top": [{"id": m.id, "title": m.title, "promo_score": m.promo_score, "status": m.status} for m in matches[:5]],
    }


@router.get("/competitors")
def competitors(c: Viewer) -> list[dict[str, Any]]:
    rows = c.db.scalars(select(Competitor).where(Competitor.workspace_id == c.ws).order_by(Competitor.id.desc()))
    return [_competitor(c, r) for r in rows]


@router.post("/competitors", status_code=201)
def add_competitor(body: CompetitorIn, c: Reviewer) -> dict[str, Any]:
    if not body.domains and not body.keywords:
        raise HTTPException(422, "Add at least one domain or phrase to look for")
    row = Competitor(workspace_id=c.ws, **body.model_dump())
    c.db.add(row)
    c.db.flush()
    c.audit("competitor.create", "competitor", row.id, name=row.name)
    c.db.commit()
    return _competitor(c, row)


@router.put("/competitors/{competitor_id}")
def edit_competitor(competitor_id: int, body: CompetitorIn, c: Reviewer) -> dict[str, Any]:
    row = c.get(Competitor, competitor_id)
    if not body.domains and not body.keywords:
        raise HTTPException(422, "Add at least one domain or phrase to look for")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    c.audit("competitor.update", "competitor", row.id)
    c.db.commit()
    return _competitor(c, row)


@router.delete("/competitors/{competitor_id}", status_code=204)
def delete_competitor(competitor_id: int, c: Reviewer) -> None:
    row = c.get(Competitor, competitor_id)
    c.audit("competitor.delete", "competitor", row.id, name=row.name)
    c.db.delete(row)
    c.db.commit()


@router.post("/competitors/{competitor_id}/scan", status_code=202)
def scan_competitor(competitor_id: int, c: Reviewer) -> dict[str, str]:
    row, ctx = c.get(Competitor, competitor_id), c.ctx
    if ctx.source(c.workspace) is None:
        raise HTTPException(409, str(EngineError("Connect a YouTube API key in Integrations first")))
    c.audit("competitor.scan", "competitor", row.id)
    c.db.commit()
    ctx.engine.submit(c.ws, lambda workspace, stop: scan(ctx, workspace, competitor_id, stop))
    return {"detail": f"Looking for creators who promote {row.name}"}


# Fraud shield ----------------------------------------------------------------------


class FraudIn(BaseModel):
    kind: Literal["handle", "email", "discord", "domain"]
    value: str = Field(min_length=2, max_length=200)
    reason: str = Field("", max_length=300)


def _fraud(row: FraudEntry) -> dict[str, Any]:
    fields = ("id", "kind", "value", "reason", "creator_id")
    return {f: getattr(row, f) for f in fields} | {"created_at": iso(row.created_at)}


@router.get("/fraud")
def blacklist(c: Viewer, limit: int = Query(200, ge=1, le=1000)) -> list[dict[str, Any]]:
    rows = c.db.scalars(
        select(FraudEntry).where(FraudEntry.workspace_id == c.ws).order_by(FraudEntry.id.desc()).limit(limit)
    )
    return [_fraud(r) for r in rows]


@router.post("/fraud", status_code=201)
def add_fraud(body: FraudIn, c: Reviewer) -> dict[str, Any]:
    value = fraud.normalise(body.kind, body.value)
    if not value:
        raise HTTPException(422, "That value has nothing to match")
    existing = select(FraudEntry).filter_by(workspace_id=c.ws, kind=body.kind, value=value)
    if c.db.scalar(existing):
        raise HTTPException(409, "That is already on the blacklist")
    fraud.add(c.db, c.ws, body.kind, value, body.reason or "Added by hand")
    c.audit("fraud.create", "fraud", None, kind=body.kind, value=value)
    c.db.commit()
    return _fraud(c.db.scalars(existing).one())


@router.delete("/fraud/{entry_id}", status_code=204)
def delete_fraud(entry_id: int, c: Admin) -> None:
    row = c.get(FraudEntry, entry_id)
    _removed(c).put((c.ws, entry_id), fields(row))
    c.audit("fraud.delete", "fraud", row.id, kind=row.kind, value=row.value)
    c.db.delete(row)
    c.db.commit()


def _removed(c: Viewer) -> Recent:
    return c.ctx.services.setdefault("removed_fraud", Recent())


@router.post("/fraud/{entry_id}/restore", status_code=201)
def restore_fraud(entry_id: int, c: Admin) -> dict[str, Any]:
    """Undo a removal: the same entry, still tied to the creator it came from."""
    row = _removed(c).take((c.ws, entry_id))
    if not row:
        raise HTTPException(404, "That entry can no longer be brought back")
    same = select(FraudEntry.id).filter_by(workspace_id=c.ws, kind=row["kind"], value=row["value"])
    if c.db.scalar(same):
        raise HTTPException(409, "That is already on the blacklist")
    entry = FraudEntry(**row)
    c.db.add(entry)
    c.db.flush()
    c.audit("fraud.restore", "fraud", entry.id, kind=entry.kind, value=entry.value)
    c.db.commit()
    return _fraud(entry)


@router.get("/network")
def creator_network(c: Viewer) -> dict[str, Any]:
    return network(c.db, c.ws)
