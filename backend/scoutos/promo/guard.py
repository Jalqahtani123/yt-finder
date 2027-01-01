"""Checks that sponsored videos stay public and keep their link: 1 hour, 1, 7 and 30 days after they go live."""

from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..db.models import PromoCampaign, PromoSnapshot, Workspace
from ..discovery.source import VideoData
from ..youtube.client import YouTubeError
from ..youtube.quota import QuotaExhausted

log = logging.getLogger(__name__)
CHECKS = (
    ("T+1h", timedelta(hours=1)),
    ("T+24h", timedelta(days=1)),
    ("T+7d", timedelta(days=7)),
    ("T+30d", timedelta(days=30)),
)
PROBLEMS = {
    "gone": "The video was deleted or made private",
    "missing_link": "The tracking link or code is no longer in the description",
}


class PromoError(ValueError):
    """Safe to show."""


def video_id(url: str) -> str:
    parts = urlsplit(url.strip() if "://" in url else f"https://{url.strip()}")
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    if host == "youtu.be":
        found = parts.path.strip("/").split("/")[0]
    elif host == "youtube.com":
        pieces = parts.path.strip("/").split("/")
        named = pieces[1] if len(pieces) > 1 and pieces[0] in ("shorts", "live", "embed") else ""
        found = parse_qs(parts.query).get("v", [named])[0]
    else:
        found = ""
    return found if re.fullmatch(r"[\w-]{6,40}", found) else ""


def link_present(promo: PromoCampaign, description: str) -> bool:
    text = description.lower()
    link = re.sub(r"^https?://(www\.)?", "", promo.tracking_url.lower()).rstrip("/")
    if link and link in text:
        return True
    code = re.escape(promo.tracking_code.lower())
    return bool(re.search(rf"(?<![a-z0-9]){code}(?![a-z0-9])", text))


def set_live(ctx: AppContext, workspace: Workspace, promo_id: int, url: str, now: datetime | None = None) -> None:
    """Attach the published video and schedule its four checks, counted from when it was published."""
    now, vid = now or utcnow(), video_id(url)
    if not vid:
        raise PromoError("Paste the address of a YouTube video")
    live_at = now
    source = ctx.source(workspace)
    if source:
        try:
            found = source.videos_by_id([vid]).get(vid)
        except (YouTubeError, QuotaExhausted) as exc:
            log.warning("Could not look the video up now: %s", exc)
        else:
            if not found:
                raise PromoError("That video does not exist or is private")
            live_at = min(found.published_at or now, now)
    with ctx.db.session() as s:
        promo = s.get_one(PromoCampaign, promo_id)
        promo.video_id, promo.video_url = vid, f"https://www.youtube.com/watch?v={vid}"
        promo.live_at, promo.status, promo.guard_status = live_at, "live", "waiting"
        promo.snapshots.clear()
        s.flush()
        promo.snapshots.extend(PromoSnapshot(label=label, due_at=live_at + delta) for label, delta in CHECKS)
        record(s, workspace.id, "promo", f"{promo.creator.title}'s video is live", "success")
        emit(s, workspace.id, "promos", {"promo_id": promo_id})


def _apply(s: Session, promo: PromoCampaign, due: list[PromoSnapshot], video: VideoData | None, now: datetime) -> None:
    for late in due[:-1]:  # the server was off; only today's state can be known
        late.status, late.detail = "missed", "ScoutOS was not running at the time"
    shot = due[-1]
    shot.taken_at = now
    if video is None:
        shot.status = "gone"
    else:
        shot.views, shot.likes, shot.comments = video.views, video.likes, video.comments
        shot.link_present = link_present(promo, video.description)
        shot.status = "ok" if shot.link_present else "missing_link"
    shot.detail = PROBLEMS.get(shot.status, "")
    before = promo.guard_status
    promo.guard_status = "ok" if shot.status == "ok" else "alert"
    if shot.label == CHECKS[-1][0]:
        promo.status = "completed"
    name = promo.creator.title
    if shot.status in PROBLEMS:
        record(s, promo.workspace_id, "guard", f"{name}, {shot.label}: {shot.detail}", "error")
        data = {"title": f"Check {name}'s sponsored video", "body": f"{shot.detail}.", "path": "/outreach?tab=promos"}
        emit(s, promo.workspace_id, "promo.alert", data)
    elif before == "alert":
        record(s, promo.workspace_id, "guard", f"{name}'s video has its link back", "success")
    emit(s, promo.workspace_id, "promos", {"promo_id": promo.id})


RECHECK = "Now"  # an extra look a person asked for. The planned ones stay as they are


def recheck(ctx: AppContext, workspace: Workspace, promo_id: int, now: datetime | None = None) -> bool:
    """Look at the video right now. False if there is no video yet or no way to look."""
    now = now or utcnow()
    with ctx.db.session() as s:
        vid = s.get_one(PromoCampaign, promo_id).video_id
    source = ctx.source(workspace)
    if not vid or source is None:
        return False
    video = source.videos_by_id([vid]).get(vid)
    with ctx.db.session() as s:
        promo = s.get_one(PromoCampaign, promo_id)
        due = [x for x in promo.snapshots if x.status == "pending" and x.due_at <= now]
        if not due:
            shot = next((x for x in promo.snapshots if x.label == RECHECK), None)
            if not shot:
                shot = PromoSnapshot(label=RECHECK, due_at=now)
                promo.snapshots.append(shot)
            shot.due_at, shot.link_present = now, None
            due = [shot]
        _apply(s, promo, due, video, now)
    return True


def run_checks(ctx: AppContext, workspace: Workspace, now: datetime | None = None) -> int:
    """Take every due snapshot."""
    now = now or utcnow()
    where = [PromoCampaign.workspace_id == workspace.id, PromoSnapshot.taken_at.is_(None)]
    where += [PromoSnapshot.status == "pending", PromoCampaign.video_id != "", PromoSnapshot.due_at <= now]
    with ctx.db.session() as s:
        rows = s.execute(
            select(PromoCampaign.id, PromoCampaign.video_id)
            .join(PromoSnapshot, PromoSnapshot.promo_id == PromoCampaign.id)
            .where(*where)
            .distinct()
        ).all()
    if not rows:
        return 0
    source = ctx.source(workspace)
    if source is None:
        return 0
    videos = source.videos_by_id([video for _, video in rows])
    with ctx.db.session() as s:
        for pid, vid in rows:
            promo = s.get_one(PromoCampaign, pid)
            due = [x for x in promo.snapshots if x.status == "pending" and x.due_at <= now]
            _apply(s, promo, due, videos.get(vid), now)
    return len(rows)
