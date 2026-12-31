"""Platform-neutral records and the interface every discovery source implements."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol


@dataclass
class ChannelData:
    platform_id: str
    title: str
    platform: str = "youtube"
    handle: str = ""
    description: str = ""
    url: str = ""
    avatar_url: str = ""
    country: str = ""
    language: str = ""
    subscribers: int = 0
    total_views: int = 0
    video_count: int = 0
    uploads_playlist: str = ""
    links: list[str] = field(default_factory=list)


@dataclass
class VideoData:
    video_id: str
    title: str
    description: str = ""
    published_at: datetime | None = None
    duration_seconds: int = 0
    views: int = 0
    likes: int = 0
    comments: int = 0
    thumbnail_url: str = ""
    language: str = ""

    @property
    def is_short(self) -> bool:
        """The API has no Shorts flag. Up to 60s is a Short; up to 3 minutes only if tagged as one."""
        if 0 < self.duration_seconds <= 60:
            return True
        tagged = "#short" in f"{self.title} {self.description}".lower()
        return tagged and 0 < self.duration_seconds <= 180


@dataclass
class SearchPage:
    channel_ids: list[str]
    next_page_token: str | None = None


class DiscoverySource(Protocol):
    def search(self, text: str, region: str, language: str, page_token: str | None) -> SearchPage: ...
    def channels(self, ids: list[str]) -> list[ChannelData]: ...
    def channel_by_handle(self, handle: str) -> ChannelData | None: ...
    def recent_videos(self, channels: list[ChannelData], per_channel: int) -> dict[str, list[VideoData]]: ...
    def videos_by_id(self, ids: list[str]) -> dict[str, VideoData]: ...
    def top_comments(self, video_id: str) -> list[str]: ...
    def featured_channels(self, channel_id: str) -> list[str]: ...
