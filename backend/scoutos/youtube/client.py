"""YouTube Data API v3 client: batched, quota-metered, with backoff."""

from __future__ import annotations

import logging
import random
import re
import time
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import httpx

from ..core.clock import parse_rfc3339, utcnow
from ..discovery.source import ChannelData, SearchPage, VideoData
from .quota import Bucket, QuotaExhausted, QuotaTracker

log = logging.getLogger(__name__)
BASE = "https://www.googleapis.com/youtube/v3"
_DURATION = re.compile(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")
_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded"}
_RETRY_REASONS = {"rateLimitExceeded", "userRateLimitExceeded", "backendError"}


class YouTubeError(RuntimeError):
    def __init__(self, message: str, status: int = 0, reason: str = "") -> None:
        super().__init__(message)
        self.status, self.reason = status, reason


def parse_duration(value: str) -> int:
    match = _DURATION.fullmatch(value or "")
    if not match:
        return 0
    days, hours, minutes, seconds = (int(g or 0) for g in match.groups())
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def _batches(items: list[str], size: int = 50) -> Iterator[list[str]]:
    unique = list(dict.fromkeys(items))
    for start in range(0, len(unique), size):
        yield unique[start : start + size]


def _int(stats: dict[str, Any], key: str) -> int:
    return int(stats.get(key) or 0)


def _thumb(snippet: dict[str, Any]) -> str:
    thumbs = snippet.get("thumbnails") or {}
    for size in ("high", "medium", "default"):
        if size in thumbs:
            return thumbs[size].get("url", "")
    return ""


class YouTubeClient:
    def __init__(
        self,
        api_key: str,
        quota: QuotaTracker,
        http: httpx.Client,
        sleep: Callable[[float], None] = time.sleep,
        max_attempts: int = 4,
    ) -> None:
        self._key, self.quota, self._http, self._sleep = api_key, quota, http, sleep
        self._max_attempts = max_attempts

    def _get(self, resource: str, params: dict[str, Any], bucket: Bucket = Bucket.GENERAL) -> dict[str, Any]:
        clean = {k: v for k, v in params.items() if v not in (None, "")}
        for attempt in range(1, self._max_attempts + 1):
            self.quota.spend(bucket)
            try:
                # Key goes in a header, not the URL, so it cannot leak through request logs.
                response = self._http.get(f"{BASE}/{resource}", params=clean, headers={"X-Goog-Api-Key": self._key})
            except httpx.TransportError as exc:
                if attempt == self._max_attempts:
                    raise YouTubeError(f"YouTube is unreachable: {type(exc).__name__}") from exc
                self._backoff(attempt)
                continue
            if response.status_code == 200:
                return response.json()
            reason, message = self._error(response)
            if reason in _QUOTA_REASONS:
                self.quota.mark_exhausted(bucket)
                raise QuotaExhausted(bucket)
            retryable = response.status_code in (429, 500, 502, 503, 504) or reason in _RETRY_REASONS
            if not retryable or attempt == self._max_attempts:
                raise YouTubeError(message, response.status_code, reason)
            self._backoff(attempt)
        raise AssertionError("unreachable")

    def _backoff(self, attempt: int) -> None:
        self._sleep(min(30.0, 2 ** (attempt - 1)) + random.uniform(0, 0.5))

    @staticmethod
    def _error(response: httpx.Response) -> tuple[str, str]:
        try:
            error = response.json()["error"]
            reason = (error.get("errors") or [{}])[0].get("reason", "")
            return reason, re.sub(r"<[^>]+>", "", error.get("message", "")) or f"HTTP {response.status_code}"
        except (ValueError, KeyError, TypeError):
            return "", f"YouTube returned HTTP {response.status_code}"

    # Discovery -----------------------------------------------------------------

    def search(self, text: str, region: str = "", language: str = "", page_token: str | None = None) -> SearchPage:
        """Search recent videos rather than channels: every hit is someone who still uploads."""
        data = self._get(
            "search",
            {
                "part": "snippet",
                "type": "video",
                "q": text,
                "maxResults": 50,
                "regionCode": region.upper(),
                "relevanceLanguage": language,
                "publishedAfter": (utcnow() - timedelta(days=120)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "pageToken": page_token,
            },
            Bucket.SEARCH,
        )
        ids = [item["snippet"]["channelId"] for item in data.get("items", []) if "channelId" in item["snippet"]]
        return SearchPage(list(dict.fromkeys(ids)), data.get("nextPageToken"))

    _CHANNEL_PARTS = "snippet,statistics,contentDetails,brandingSettings"

    def channels(self, ids: list[str]) -> list[ChannelData]:
        found: list[ChannelData] = []
        for batch in _batches(ids):
            data = self._get("channels", {"part": self._CHANNEL_PARTS, "id": ",".join(batch), "maxResults": 50})
            found += [self._channel(item) for item in data.get("items", [])]
        return found

    def channel_by_handle(self, handle: str) -> ChannelData | None:
        data = self._get("channels", {"part": self._CHANNEL_PARTS, "forHandle": handle})
        items = data.get("items") or []
        return self._channel(items[0]) if items else None

    @staticmethod
    def _channel(item: dict[str, Any]) -> ChannelData:
        snippet, stats = item["snippet"], item.get("statistics", {})
        branding = item.get("brandingSettings", {}).get("channel", {})
        handle = snippet.get("customUrl", "")
        return ChannelData(
            platform_id=item["id"],
            title=snippet.get("title", ""),
            handle=handle,
            description=snippet.get("description", ""),
            url=f"https://www.youtube.com/{handle or 'channel/' + item['id']}",
            avatar_url=_thumb(snippet),
            country=snippet.get("country") or branding.get("country") or "",
            language=(snippet.get("defaultLanguage") or branding.get("defaultLanguage") or "").split("-")[0],
            subscribers=_int(stats, "subscriberCount"),
            total_views=_int(stats, "viewCount"),
            video_count=_int(stats, "videoCount"),
            uploads_playlist=item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", ""),
        )

    def recent_videos(self, channels: list[ChannelData], per_channel: int = 15) -> dict[str, list[VideoData]]:
        """One playlistItems call per channel, then every video ID across channels in batches of 50."""
        owner: dict[str, str] = {}
        for channel in channels:
            if not channel.uploads_playlist:
                continue
            try:
                data = self._get(
                    "playlistItems",
                    {"part": "contentDetails", "playlistId": channel.uploads_playlist, "maxResults": per_channel},
                )
            except YouTubeError as exc:
                if exc.status == 404:  # channel has no public uploads
                    continue
                raise
            for item in data.get("items", []):
                owner[item["contentDetails"]["videoId"]] = channel.platform_id
        result: dict[str, list[VideoData]] = {c.platform_id: [] for c in channels}
        for video_id, video in self.videos_by_id(list(owner)).items():
            result[owner[video_id]].append(video)
        for videos in result.values():
            videos.sort(key=lambda v: v.published_at or utcnow(), reverse=True)
        return result

    def videos_by_id(self, ids: list[str]) -> dict[str, VideoData]:
        found: dict[str, VideoData] = {}
        for batch in _batches(ids):
            data = self._get(
                "videos", {"part": "snippet,contentDetails,statistics", "id": ",".join(batch), "maxResults": 50}
            )
            for item in data.get("items", []):
                snippet, stats = item["snippet"], item.get("statistics", {})
                language = snippet.get("defaultAudioLanguage") or snippet.get("defaultLanguage") or ""
                found[item["id"]] = VideoData(
                    video_id=item["id"],
                    title=snippet.get("title", ""),
                    description=snippet.get("description", ""),
                    published_at=parse_rfc3339(snippet.get("publishedAt")),
                    duration_seconds=parse_duration(item.get("contentDetails", {}).get("duration", "")),
                    views=_int(stats, "viewCount"),
                    likes=_int(stats, "likeCount"),
                    comments=_int(stats, "commentCount"),
                    thumbnail_url=_thumb(snippet),
                    language=language.split("-")[0],
                )
        return found

    def top_comments(self, video_id: str) -> list[str]:
        try:
            data = self._get(
                "commentThreads",
                {
                    "part": "snippet",
                    "videoId": video_id,
                    "order": "relevance",
                    "maxResults": 50,
                    "textFormat": "plainText",
                },
            )
        except YouTubeError as exc:
            if exc.status in (403, 404):  # comments disabled
                return []
            raise
        return [i["snippet"]["topLevelComment"]["snippet"]["textDisplay"] for i in data.get("items", [])]

    def featured_channels(self, channel_id: str) -> list[str]:
        data = self._get("channelSections", {"part": "contentDetails", "channelId": channel_id})
        ids: list[str] = []
        for item in data.get("items", []):
            ids += item.get("contentDetails", {}).get("channels", [])
        return list(dict.fromkeys(i for i in ids if i != channel_id))

    def ping(self) -> None:
        self._get("i18nLanguages", {"part": "snippet"})
