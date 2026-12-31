"""TikTok Research API hashtag tracker. TikTok has to approve each applicant; there is no scraping fallback."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import UTC, datetime, timedelta

from ...core.clock import utcnow
from ...db.models import Workspace
from ..source import ChannelData, VideoData
from .base import PlatformConnector, Profile, topics

API = "https://open.tiktokapis.com/v2/research"
VIDEO_FIELDS = (
    "id,video_description,create_time,region_code,view_count,like_count,comment_count,username,video_duration"
)
USER_FIELDS = "display_name,bio_description,avatar_url,follower_count,video_count"


class TikTok(PlatformConnector):
    id, name = "tiktok", "TikTok"
    token_url = "https://open.tiktokapis.com/v2/oauth/token/"

    def client_fields(self) -> dict[str, str]:
        return {"client_key": self.credentials["client_key"], "client_secret": self.credentials["client_secret"]}

    def _post(self, path: str, fields: str, body: dict) -> dict:
        response = self.http.post(f"{API}/{path}/", params={"fields": fields}, json=body, headers=self.headers())
        return self._json(response).get("data", {})

    def discover(self, workspace: Workspace, limit: int = 10) -> list[Profile]:
        tags = [re.sub(r"[^\w]", "", t.lower()) for t in topics(workspace, 5)]
        conditions = [{"operation": "IN", "field_name": "hashtag_name", "field_values": tags}]
        if workspace.target_regions:
            conditions.append(
                {"operation": "IN", "field_name": "region_code", "field_values": workspace.target_regions}
            )
        today = utcnow()
        data = self._post(
            "video/query",
            VIDEO_FIELDS,
            {
                "query": {"and": conditions},
                "start_date": f"{today - timedelta(days=28):%Y%m%d}",
                "end_date": f"{today:%Y%m%d}",
                "max_count": 100,
            },
        )
        by_user: dict[str, list[dict]] = defaultdict(list)
        for video in data.get("videos", []):
            by_user[video["username"]].append(video)
        ranked = sorted(by_user, key=lambda u: -sum(v.get("view_count", 0) for v in by_user[u]))
        return [self._profile(name, by_user[name]) for name in ranked[:limit]]

    def _profile(self, username: str, videos: list[dict]) -> Profile:
        user = self._post("user/info", USER_FIELDS, {"username": username})
        return Profile(
            ChannelData(
                platform="tiktok",
                platform_id=username,
                title=user.get("display_name") or username,
                handle=f"@{username}",
                description=user.get("bio_description", ""),
                url=f"https://www.tiktok.com/@{username}",
                avatar_url=user.get("avatar_url", ""),
                country=videos[0].get("region_code", ""),
                subscribers=int(user.get("follower_count", 0)),
                video_count=int(user.get("video_count", 0)),
            ),
            [
                VideoData(
                    video_id=f"tiktok-{v['id']}",
                    title=(v.get("video_description") or "TikTok video")[:300],
                    published_at=datetime.fromtimestamp(v["create_time"], UTC),
                    duration_seconds=int(v.get("video_duration", 30)),
                    views=int(v.get("view_count", 0)),
                    likes=int(v.get("like_count", 0)),
                    comments=int(v.get("comment_count", 0)),
                )
                for v in videos
            ],
        )
