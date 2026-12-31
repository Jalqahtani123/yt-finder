"""Creator payloads shared by several endpoints."""

from __future__ import annotations

from typing import Any

from ..core.clock import iso
from ..db.models import Creator

_CARD = (
    "id", "platform", "handle", "title", "url", "avatar_url", "country", "declared_language", "spoken_language",
    "spoken_confidence", "subscribers", "total_views", "video_count", "avg_views", "engagement_rate",
    "view_sub_ratio", "shorts_ratio", "uploads_per_week", "integrity_badge", "integrity_score", "integrity_notes",
    "brand_safety", "email", "discord", "twitter", "instagram", "source_type", "ai_score", "promo_score",
    "committee", "pitch_hook", "recommended_format", "cpm_low", "cpm_high", "status", "stage", "filtered_reason",
)  # fmt: skip


def creator_brief(c: Creator) -> dict[str, Any]:
    fields = ("id", "platform", "title", "handle", "url", "avatar_url", "country", "email", "subscribers",
              "avg_views", "ai_score", "stage", "status", "recommended_format")  # fmt: skip
    return {f: getattr(c, f) for f in fields}


def creator_out(c: Creator, full: bool = False) -> dict[str, Any]:
    data = {f: getattr(c, f) for f in _CARD}
    speech = {k: v for k, v in (c.speech or {}).items() if k != "excerpts"}
    data |= {
        "speech": speech,
        "last_upload_at": iso(c.last_upload_at),
        "found_at": iso(c.found_at),
        "reviewed_at": iso(c.reviewed_at),
        "query": c.query.text if c.query else "",
        "videos": [
            {
                "video_id": v.video_id,
                "title": v.title,
                "views": v.views,
                "likes": v.likes,
                "comments": v.comments,
                "is_short": v.is_short,
                "duration_seconds": v.duration_seconds,
                "thumbnail_url": v.thumbnail_url,
                "published_at": iso(v.published_at),
            }
            for v in c.videos[: 15 if full else 4]
        ],
    }
    if full:
        data |= {"description": c.description, "emails": c.emails, "links": c.links}
    return data
