"""Twitch Helix, with an app access token."""

from __future__ import annotations

import re

from ...core.clock import parse_rfc3339
from ...db.models import Workspace
from ..source import ChannelData, VideoData
from .base import ConnectorError, PlatformConnector, Profile, topics

API = "https://api.twitch.tv/helix"
_LENGTH = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


def seconds(value: str) -> int:
    h, m, s = (
        (int(g or 0) for g in _LENGTH.fullmatch(value or "").groups()) if _LENGTH.fullmatch(value or "") else (0,) * 3
    )
    return h * 3600 + m * 60 + s


class Twitch(PlatformConnector):
    id, name = "twitch", "Twitch"
    token_url = "https://id.twitch.tv/oauth2/token"

    def headers(self) -> dict[str, str]:
        return {**super().headers(), "Client-Id": self.credentials["client_id"]}

    def discover(self, workspace: Workspace, limit: int = 10) -> list[Profile]:
        found: dict[str, str] = {}  # user id -> broadcaster language
        for topic in topics(workspace):
            for item in self.get(f"{API}/search/channels", {"query": topic, "first": 40}).get("data", []):
                language = item.get("broadcaster_language", "")
                if not workspace.target_languages or language in workspace.target_languages:
                    found.setdefault(item["id"], language)
        if not found:
            return []
        ids = list(found)[:limit]
        users = self.get(f"{API}/users", [("id", i) for i in ids]).get("data", [])
        return [self._profile(user, found[user["id"]]) for user in users]

    def _followers(self, user_id: str) -> int:
        try:
            return int(self.get(f"{API}/channels/followers", {"broadcaster_id": user_id}).get("total", 0))
        except ConnectorError:
            return 0  # shown as unknown

    def _profile(self, user: dict, language: str) -> Profile:
        videos = self.get(f"{API}/videos", {"user_id": user["id"], "type": "archive", "first": 15}).get("data", [])
        return Profile(
            ChannelData(
                platform="twitch",
                platform_id=user["id"],
                title=user["display_name"],
                handle=f"@{user['login']}",
                description=user.get("description", ""),
                url=f"https://www.twitch.tv/{user['login']}",
                avatar_url=user.get("profile_image_url", ""),
                language=language,
                subscribers=self._followers(user["id"]),
                video_count=len(videos),
            ),
            [
                VideoData(
                    video_id=f"twitch-{v['id']}",
                    title=v["title"][:300],
                    description=v.get("description", ""),
                    published_at=parse_rfc3339(v.get("published_at")),
                    duration_seconds=seconds(v.get("duration", "")),
                    views=int(v.get("view_count", 0)),
                    thumbnail_url=v.get("thumbnail_url", "").replace("%{width}", "480").replace("%{height}", "270"),
                    language=v.get("language", language),
                )
                for v in videos
            ],
        )
