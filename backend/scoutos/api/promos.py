"""Booked promos, briefs, launch waves, budget, results and the telemetry webhook."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from ..core.clock import iso
from ..core.deps import Admin, Ctx, Db, Reviewer, Viewer
from ..core.events import emit
from ..db.models import Campaign, Creator, LaunchWave, PromoCampaign, Workspace
from ..discovery.graph import network
from ..outreach.sender import cancel_pending
from ..outreach.stages import StageError
from ..outreach.windows import zone_name
from ..promo import telemetry
from ..promo.attribution import results
from ..promo.booking import book, clean_code, reschedule_wave, tracking_url, unique_code
from ..promo.brief import brief, to_markdown, to_pdf, write_hooks
from ..promo.budget import pacing, plan
from ..promo.guard import PromoError, run_checks, set_live
from ..youtube.client import YouTubeError
from ..youtube.quota import QuotaExhausted
from .onboarding import new_telemetry_token

router = APIRouter(prefix="/api", tags=["promos"])
Format = Literal["shorts", "dedicated", "integration"]


class PromoIn(BaseModel):
    price: float = Field(0, ge=0, le=10_000_000)
    format: Format | None = None
    drop_at: AwareDatetime | None = None
    campaign_id: int | None = None
    wave_id: int | None = None
    tracking_code: str = Field("", max_length=40)
    tracking_url: str = Field("", max_length=400, pattern=r"^(https?://\S+)?$")


class BookIn(PromoIn):
    creator_id: int


class PromoPatch(PromoIn):
    status: Literal["booked", "live", "completed", "cancelled"] | None = None
    notes: str | None = Field(None, max_length=2000)


def promo_out(p: PromoCampaign) -> dict[str, Any]:
    fields = (
        "id", "creator_id", "campaign_id", "wave_id", "format", "price", "currency", "tracking_code", "tracking_url",
        "video_url", "status", "guard_status", "share_token",
    )  # fmt: skip
    shots = ("label", "status", "views", "likes", "comments", "link_present", "detail")
    return {f: getattr(p, f) for f in fields} | {
        "title": p.creator.title,
        "avatar_url": p.creator.avatar_url,
        "timezone": zone_name(p.creator.country),
        "drop_at": iso(p.drop_at),
        "live_at": iso(p.live_at),
        "notes": p.brief.get("notes", ""),
        "snapshots": [
            {f: getattr(x, f) for f in shots} | {"due_at": iso(x.due_at), "taken_at": iso(x.taken_at)}
            for x in p.snapshots
        ],
    }


def _links(c: Viewer, body: PromoIn) -> None:
    if body.campaign_id:
        c.get(Campaign, body.campaign_id)
    if body.wave_id:
        c.get(LaunchWave, body.wave_id)


@router.get("/promos")
def promos(c: Viewer) -> dict[str, Any]:
    rows = c.db.scalars(
        select(PromoCampaign)
        .filter_by(workspace_id=c.ws)
        .options(selectinload(PromoCampaign.creator), selectinload(PromoCampaign.snapshots))
        .order_by(PromoCampaign.id.desc())
    ).all()
    return {"items": [promo_out(p) for p in rows], "results": results(c.db, c.workspace)}


@router.post("/promos", status_code=201)
def add_promo(body: BookIn, c: Reviewer) -> dict[str, Any]:
    creator = c.get(Creator, body.creator_id)
    _links(c, body)
    values = body.model_dump(exclude={"creator_id"})
    try:
        promo = book(c.db, c.workspace, creator, **values)
    except StageError as exc:
        raise HTTPException(409, str(exc)) from exc
    cancel_pending(c.db, creator.id, "Booked")
    telemetry.adopt(c.db, promo)
    c.audit("promo.create", "promo", promo.id, price=body.price)
    c.db.commit()
    promo_id = promo.id
    c.db.rollback()
    write_hooks(c.ctx, c.workspace, promo_id)
    c.db.expire_all()
    return promo_out(c.get(PromoCampaign, promo_id))


@router.patch("/promos/{promo_id}")
def edit_promo(promo_id: int, body: PromoPatch, c: Reviewer) -> dict[str, Any]:
    promo = c.get(PromoCampaign, promo_id)
    _links(c, body)
    values = body.model_dump(exclude_unset=True)
    notes = values.pop("notes", None)
    if notes is not None:
        promo.brief = {**promo.brief, "notes": notes.strip()}
    code = clean_code(values.pop("tracking_code", ""))
    if code and code != promo.tracking_code:
        old = tracking_url(c.workspace.product_url, promo.tracking_code)
        promo.tracking_code = unique_code(c.db, c.ws, code)
        if promo.tracking_url == old and not values.get("tracking_url"):
            values["tracking_url"] = tracking_url(c.workspace.product_url, promo.tracking_code)
        telemetry.adopt(c.db, promo)
    for key, value in values.items():
        if value is not None or key in ("drop_at", "campaign_id", "wave_id"):
            setattr(promo, key, value)
    c.audit("promo.update", "promo", promo.id, fields=sorted(body.model_fields_set))
    emit(c.db, c.ws, "promos", {"promo_id": promo.id})
    c.db.commit()
    return promo_out(promo)


@router.delete("/promos/{promo_id}", status_code=204)
def delete_promo(promo_id: int, c: Admin) -> None:
    promo = c.get(PromoCampaign, promo_id)
    c.audit("promo.delete", "promo", promo.id, creator=promo.creator.title)
    c.db.delete(promo)
    emit(c.db, c.ws, "promos", {"promo_id": promo_id})
    c.db.commit()


class LiveIn(BaseModel):
    url: str = Field(min_length=5, max_length=400)


@router.post("/promos/{promo_id}/live")
def go_live(promo_id: int, body: LiveIn, c: Reviewer) -> dict[str, Any]:
    c.get(PromoCampaign, promo_id)
    c.db.rollback()
    try:
        set_live(c.ctx, c.workspace, promo_id, body.url)
    except PromoError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.audit("promo.live", "promo", promo_id)
    c.db.commit()
    c.db.expire_all()
    return promo_out(c.get(PromoCampaign, promo_id))


@router.post("/promos/{promo_id}/check")
def check_now(promo_id: int, c: Reviewer) -> dict[str, Any]:
    c.get(PromoCampaign, promo_id)
    c.db.rollback()
    if c.ctx.source(c.workspace) is None:
        raise HTTPException(409, "Connect a YouTube API key in Integrations first")
    try:
        if not run_checks(c.ctx, c.workspace, promo_id=promo_id):
            raise HTTPException(409, "Every check for this video is done")
    except (YouTubeError, QuotaExhausted) as exc:
        raise HTTPException(503, str(exc)) from exc
    c.db.expire_all()
    return promo_out(c.get(PromoCampaign, promo_id))


# Briefs ----------------------------------------------------------------------------


def _file(content: bytes | str, promo: PromoCampaign, kind: str) -> Response:
    media = {"md": "text/markdown; charset=utf-8", "pdf": "application/pdf"}[kind]
    name = f"brief-{promo.tracking_code.lower()}.{kind}"
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/promos/{promo_id}/brief")
def read_brief(promo_id: int, c: Viewer) -> dict[str, Any]:
    return brief(c.workspace, c.get(PromoCampaign, promo_id))


@router.post("/promos/{promo_id}/hooks")
def new_hooks(promo_id: int, c: Reviewer) -> dict[str, Any]:
    c.get(PromoCampaign, promo_id)
    c.db.rollback()
    write_hooks(c.ctx, c.workspace, promo_id)
    c.db.expire_all()
    return brief(c.workspace, c.get(PromoCampaign, promo_id))


def _shared(db: Db, token: str) -> tuple[Workspace, PromoCampaign]:
    promo = db.scalar(select(PromoCampaign).filter_by(share_token=token)) if len(token) >= 24 else None
    if not promo or promo.status == "cancelled":
        raise HTTPException(404, "This brief is no longer available")
    return db.get_one(Workspace, promo.workspace_id), promo


@router.get("/briefs/{token}")
def public_brief(token: str, db: Db) -> dict[str, Any]:
    """Open to anyone with the link, so the creator needs no account."""
    return brief(*_shared(db, token))


@router.get("/briefs/{token}/download")
def download_brief(token: str, db: Db, format: Literal["md", "pdf"] = "pdf") -> Response:
    workspace, promo = _shared(db, token)
    return _file(to_pdf(workspace, promo) if format == "pdf" else to_markdown(workspace, promo), promo, format)


# Launch waves ----------------------------------------------------------------------


class WaveIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    drop_at: AwareDatetime
    stagger_minutes: int = Field(0, ge=0, le=1440)
    notes: str = Field("", max_length=1000)
    promo_ids: list[int] | None = Field(None, max_length=100)


def _wave_promos(c: Viewer, wave_id: int) -> list[PromoCampaign]:
    rows = c.db.scalars(select(PromoCampaign).filter_by(workspace_id=c.ws, wave_id=wave_id))
    return sorted(rows, key=lambda p: (p.drop_at or datetime.max.replace(tzinfo=UTC), p.id))


def _wave(c: Viewer, w: LaunchWave, peers: list[set[int]], names: dict[int, dict[str, Any]]) -> dict[str, Any]:
    members = _wave_promos(c, w.id)
    inside = {p.creator_id for p in members}
    connected = {i for group in peers if group & inside for i in group} - inside
    return {
        "id": w.id,
        "name": w.name,
        "drop_at": iso(w.drop_at),
        "stagger_minutes": w.stagger_minutes,
        "notes": w.notes,
        "slots": [
            {
                "promo_id": p.id,
                "creator_id": p.creator_id,
                "title": p.creator.title,
                "drop_at": iso(p.drop_at),
                "timezone": zone_name(p.creator.country),
                "status": p.status,
                "views": p.creator.avg_views,
            }
            for p in members
        ],
        "connected": [names[i] for i in sorted(connected)][:8],
    }


@router.get("/waves")
def waves(c: Viewer) -> list[dict[str, Any]]:
    clusters = network(c.db, c.ws)["clusters"]
    peers = [{m["id"] for m in cluster["members"]} for cluster in clusters]
    names = {m["id"]: {k: m[k] for k in ("id", "title", "status", "stage")} for x in clusters for m in x["members"]}
    rows = c.db.scalars(select(LaunchWave).filter_by(workspace_id=c.ws).order_by(LaunchWave.drop_at.desc()))
    return [_wave(c, w, peers, names) for w in rows]


def _save_wave(c: Reviewer, wave: LaunchWave, body: WaveIn) -> dict[str, Any]:
    for key, value in body.model_dump(exclude={"promo_ids"}).items():
        setattr(wave, key, value)
    c.db.flush()
    if body.promo_ids is not None:
        chosen = [c.get(PromoCampaign, i) for i in dict.fromkeys(body.promo_ids)]
        c.db.execute(update(PromoCampaign).where(PromoCampaign.wave_id == wave.id).values(wave_id=None))
        for promo in chosen:
            promo.wave_id = wave.id
        c.db.flush()
    else:
        chosen = _wave_promos(c, wave.id)
    reschedule_wave(chosen, wave.drop_at, wave.stagger_minutes)
    c.audit("wave.save", "wave", wave.id)
    emit(c.db, c.ws, "promos", {"wave_id": wave.id})
    c.db.commit()
    return _wave(c, wave, [], {})


@router.post("/waves", status_code=201)
def add_wave(body: WaveIn, c: Reviewer) -> dict[str, Any]:
    wave = LaunchWave(workspace_id=c.ws, name=body.name, drop_at=body.drop_at)
    c.db.add(wave)
    return _save_wave(c, wave, body)


@router.put("/waves/{wave_id}")
def edit_wave(wave_id: int, body: WaveIn, c: Reviewer) -> dict[str, Any]:
    return _save_wave(c, c.get(LaunchWave, wave_id), body)


@router.delete("/waves/{wave_id}", status_code=204)
def delete_wave(wave_id: int, c: Reviewer) -> None:
    c.db.delete(c.get(LaunchWave, wave_id))
    c.audit("wave.delete", "wave", wave_id)
    emit(c.db, c.ws, "promos", {})
    c.db.commit()


# Budget ----------------------------------------------------------------------------


class BudgetIn(BaseModel):
    budget: float = Field(gt=0, le=100_000_000)
    anchor: float | None = Field(None, ge=0, le=100)
    mid: float | None = Field(None, ge=0, le=100)
    micro: float | None = Field(None, ge=0, le=100)


@router.post("/budget/plan")
def budget_plan(body: BudgetIn, c: Viewer) -> dict[str, Any]:
    split = body.model_dump(exclude={"budget"})
    if any(v is not None for v in split.values()):
        if None in split.values() or abs(sum(split.values()) - 100) > 0.5:
            raise HTTPException(422, "The three shares must add up to 100%")
        return plan(c.db, c.workspace, body.budget, split)
    return plan(c.db, c.workspace, body.budget)


@router.get("/budget/pacing")
def budget_pacing(c: Viewer) -> list[dict[str, Any]]:
    return pacing(c.db, c.workspace)


# Telemetry -------------------------------------------------------------------------


def _workspace_for_key(ctx: Ctx, db: Db, key: str) -> Workspace:
    found = db.scalar(select(Workspace).filter_by(telemetry_token_hash=ctx.crypto.digest(key))) if key else None
    if not found:
        raise HTTPException(401, "The X-ScoutOS-Key header is missing or wrong")
    return found


Key = Annotated[str, Header(alias="X-ScoutOS-Key")]


@router.post("/telemetry/event", status_code=202, tags=["telemetry"])
def telemetry_event(
    body: telemetry.EventIn | Annotated[list[telemetry.EventIn], Field(min_length=1, max_length=500)],
    ctx: Ctx,
    db: Db,
    x_scoutos_key: Key = "",
) -> dict[str, int]:
    """Report one event, or up to 500 at once. Safe to retry."""
    workspace = _workspace_for_key(ctx, db, x_scoutos_key)
    result = telemetry.ingest(db, ctx.crypto, workspace, body if isinstance(body, list) else [body])
    if result["matched"]:
        emit(db, workspace.id, "promos", {})
    db.commit()
    return result


@router.get("/telemetry/key", tags=["telemetry"])
def telemetry_key(c: Admin) -> dict[str, Any]:
    if not c.workspace.telemetry_token_enc:
        new_telemetry_token(c.ctx, c.workspace)
        c.db.commit()
    return {
        "key": c.ctx.crypto.decrypt(c.workspace.telemetry_token_enc),
        "url": f"{c.ctx.settings.public_base_url}/api/telemetry/event",
    }


@router.post("/telemetry/key", tags=["telemetry"])
def rotate_telemetry_key(c: Admin) -> dict[str, Any]:
    new_telemetry_token(c.ctx, c.workspace)
    c.audit("telemetry.rotate", "workspace", c.ws)
    c.db.commit()
    return telemetry_key(c)
