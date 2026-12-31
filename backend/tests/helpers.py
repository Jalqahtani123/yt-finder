from __future__ import annotations

from datetime import timedelta

from scoutos.agents.transcripts import Transcript
from scoutos.core.clock import utcnow
from scoutos.db.models import Creator, CreatorVideo
from scoutos.discovery.source import ChannelData, SearchPage, VideoData

ENGLISH = (
    "welcome back everyone today we are playing a small game about a lighthouse and I think you will enjoy "
    "the quiet story because it takes its time and trusts you to notice the little details along the way"
)
GERMAN = (
    "willkommen zurück heute spielen wir ein kleines spiel über einen leuchtturm und ich glaube es wird euch "
    "gefallen weil die geschichte sich zeit lässt und euch die kleinen details selbst entdecken lässt"
)


def channel(number: int = 1, **overrides) -> ChannelData:
    values = {
        "platform_id": f"UC{number:04d}",
        "title": f"Quiet Pixel {number}",
        "handle": f"@quietpixel{number}",
        "description": f"Indie game reviews and devlogs. Business: hello@quietpixel{number}.example",
        "url": f"https://www.youtube.com/@quietpixel{number}",
        "country": "US",
        "language": "en",
        "subscribers": 20_000,
        **overrides,
    }
    return ChannelData(**values)


def videos(number: int = 1, count: int = 10, **overrides) -> list[VideoData]:
    return [
        VideoData(
            **{
                "video_id": f"v{number}-{i}",
                "title": f"Indie game review {i}: the lighthouse story",
                "published_at": utcnow() - timedelta(days=3 * i + 1),
                "duration_seconds": 700,
                "views": 6000 + 100 * i,
                "likes": 330 + 7 * i,
                "comments": 40 + i,
                "language": "en",
                **overrides,
            }
        )
        for i in range(count)
    ]


class FakeSource:
    def __init__(self, channels: list[ChannelData], uploads: dict[str, list[VideoData]] | None = None) -> None:
        self.all = {c.platform_id: c for c in channels}
        self.uploads = uploads or {c.platform_id: videos(i) for i, c in enumerate(channels, 1)}
        self.comments: dict[str, list[str]] = {}
        self.featured: dict[str, list[str]] = {}
        self.search_results: list[str] | None = None
        self.searches: list[str] = []

    def search(self, text, region, language, page_token):
        self.searches.append(text)
        return SearchPage(self.search_results if self.search_results is not None else list(self.all))

    def channels(self, ids):
        return [self.all[i] for i in ids if i in self.all]

    def channel_by_handle(self, handle):
        return next((c for c in self.all.values() if c.handle.lower() == handle.lower()), None)

    def recent_videos(self, channels, per_channel):
        return {c.platform_id: self.uploads.get(c.platform_id, [])[:per_channel] for c in channels}

    def videos_by_id(self, ids):
        return {v.video_id: v for vs in self.uploads.values() for v in vs if v.video_id in ids}

    def top_comments(self, video_id):
        return self.comments.get(video_id, [])

    def featured_channels(self, channel_id):
        return self.featured.get(channel_id, [])


class FakeTranscripts:
    def __init__(self, text: str = ENGLISH, language: str = "en") -> None:
        self.text, self.language, self.calls = text, language, []

    def fetch(self, video_id: str) -> Transcript | None:
        self.calls.append(video_id)
        text = " ".join([self.text] * 3)
        return Transcript(text, self.language, True, len(text.split()) / 2.5)


def add_creator(s, workspace_id: int, number: int = 1, **overrides) -> Creator:
    c = channel(number)
    values = {
        "workspace_id": workspace_id,
        "platform_id": c.platform_id,
        "title": c.title,
        "handle": c.handle,
        "description": c.description,
        "url": c.url,
        "country": "US",
        "spoken_language": "en",
        "subscribers": 20_000,
        "avg_views": 6000,
        "engagement_rate": 0.06,
        "email": f"hello@quietpixel{number}.example",
        "ai_score": 80,
        **overrides,
    }
    creator = Creator(**values)
    creator.videos = [
        CreatorVideo(video_id=v.video_id, title=v.title, published_at=v.published_at, duration_seconds=700, views=6000)
        for v in videos(number, 5)
    ]
    s.add(creator)
    s.flush()
    return creator
