"""Reach and cadence metrics from a channel's recent uploads."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ..core.clock import utcnow
from .source import ChannelData, VideoData

SAMPLE = 10
DEAD_AFTER_DAYS = 60


@dataclass
class ChannelMetrics:
    avg_views: float = 0.0
    avg_likes: float = 0.0
    avg_comments: float = 0.0
    engagement_rate: float = 0.0
    view_sub_ratio: float = 0.0
    shorts_ratio: float = 0.0
    uploads_per_week: float = 0.0
    last_upload_at: datetime | None = None

    @property
    def days_since_upload(self) -> int | None:
        return (utcnow() - self.last_upload_at).days if self.last_upload_at else None

    @property
    def is_dead(self) -> bool:
        days = self.days_since_upload
        return days is None or days > DEAD_AFTER_DAYS


def compute_metrics(channel: ChannelData, videos: list[VideoData]) -> ChannelMetrics:
    if not videos:
        return ChannelMetrics()
    sample = videos[:SAMPLE]
    n = len(sample)
    views = sum(v.views for v in sample) / n
    likes = sum(v.likes for v in sample) / n
    comments = sum(v.comments for v in sample) / n
    dates = sorted(v.published_at for v in videos if v.published_at)
    cadence = 0.0
    if len(dates) > 1:
        span_days = max((dates[-1] - dates[0]).total_seconds() / 86400, 1.0)
        cadence = (len(dates) - 1) / span_days * 7
    return ChannelMetrics(
        avg_views=round(views, 1),
        avg_likes=round(likes, 1),
        avg_comments=round(comments, 1),
        engagement_rate=round((likes + comments) / views, 5) if views else 0.0,
        view_sub_ratio=round(views / channel.subscribers, 4) if channel.subscribers else 0.0,
        shorts_ratio=round(sum(v.is_short for v in videos) / len(videos), 3),
        uploads_per_week=round(cadence, 2),
        last_upload_at=dates[-1] if dates else None,
    )
