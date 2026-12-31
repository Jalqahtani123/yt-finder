"""Kick's official public API. It reports who is live now, but not follower counts."""

from __future__ import annotations

from typing import Any

from ...core.clock import parse_rfc3339, utcnow
from ...db.models import Workspace
from ..source import ChannelData, VideoData
from .base import PlatformConnector, Profile, topics

API = "https://api.kick.com/public/v1"


def _rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = data.get("data") or []
    return rows if isinstance(rows, list) else [rows]


class Kick(PlatformConnector):
    id, name = "kick", "Kick"
    token_url = "https://id.kick.com/oauth/token"

    def discover(self, workspace: Workspace, limit: int = 10) -> list[Profile]:
        streams: dict[int, dict[str, Any]] = {}
        for topic in topics(workspace):
            for category in _rows(self.get(f"{API}/categories", {"q": topic}))[:2]:
                params: dict[str, Any] = {"category_id": category["id"], "limit": 50, "sort": "viewer_count"}
                if workspace.target_languages:
                    params["language"] = workspace.target_languages[0]
                for stream in _rows(self.get(f"{API}/livestreams", params)):
                    streams.setdefault(stream["broadcaster_user_id"], stream)
        chosen = list(streams)[:limit]
        if not chosen:
            return []
        rows = _rows(self.get(f"{API}/channels", [("broadcaster_user_id", i) for i in chosen]))
        channels = {c["broadcaster_user_id"]: c for c in rows}
        return [self._profile(streams[i], channels.get(i, {})) for i in chosen]

    @staticmethod
    def _profile(stream: dict[str, Any], channel: dict[str, Any]) -> Profile:
        slug, language = stream["slug"], stream.get("language", "")
        started = parse_rfc3339(stream.get("started_at")) or utcnow()
        return Profile(
            ChannelData(
                platform="kick",
                platform_id=str(stream["broadcaster_user_id"]),
                title=slug,
                handle=f"@{slug}",
                description=channel.get("channel_description", ""),
                url=f"https://kick.com/{slug}",
                avatar_url=stream.get("profile_picture", ""),
                language=language,
            ),
            [
                VideoData(
                    video_id=f"kick-{stream['broadcaster_user_id']}-{started:%Y%m%d}",
                    title=(stream.get("stream_title") or "Live stream")[:300],
                    published_at=started,
                    duration_seconds=int((utcnow() - started).total_seconds()),
                    views=int(stream.get("viewer_count", 0)),
                    thumbnail_url=stream.get("thumbnail", "") or "",
                    language=language,
                )
            ],
        )
