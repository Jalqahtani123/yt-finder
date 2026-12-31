from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from scoutos.core.clock import utcnow
from scoutos.discovery.metrics import compute_metrics
from scoutos.discovery.source import ChannelData, VideoData
from scoutos.youtube.client import YouTubeClient, YouTubeError, parse_duration
from scoutos.youtube.contacts import collab_mentions, parse_contacts
from scoutos.youtube.quota import Bucket, QuotaExhausted, QuotaTracker


def make(ctx, workspace, handler, search=100, general=10_000):
    quota = QuotaTracker(ctx.db, workspace.id, search, general)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return YouTubeClient("test-key", quota, http, sleep=lambda _: None), quota


def test_search_uses_its_own_bucket_and_full_pages(ctx, workspace):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"items": [{"snippet": {"channelId": "UC1"}}] * 2, "nextPageToken": "n"})

    client, quota = make(ctx, workspace, handler)
    page = client.search("cozy games", "us", "en")
    assert page.channel_ids == ["UC1"] and page.next_page_token == "n"
    params = seen[0].url.params
    assert params["maxResults"] == "50" and params["regionCode"] == "US"
    assert "test-key" not in str(seen[0].url) and seen[0].headers["x-goog-api-key"] == "test-key"
    snap = quota.snapshot()
    assert (snap["search"]["used"], snap["general"]["used"]) == (1, 0)


def test_ids_are_batched_by_fifty(ctx, workspace):
    sizes = []

    def handler(request):
        sizes.append(len(request.url.params["id"].split(",")))
        return httpx.Response(200, json={"items": []})

    client, quota = make(ctx, workspace, handler)
    client.channels([f"UC{i}" for i in range(120)] + ["UC1"])
    assert sizes == [50, 50, 20]
    assert quota.snapshot()["general"]["used"] == 3


def test_quota_exceeded_stops_the_day_without_retrying(ctx, workspace):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(403, json={"error": {"message": "x", "errors": [{"reason": "quotaExceeded"}]}})

    client, quota = make(ctx, workspace, handler)
    with pytest.raises(QuotaExhausted):
        client.search("a")
    with pytest.raises(QuotaExhausted):
        client.search("b")
    assert len(calls) == 1
    assert quota.snapshot()["search"]["exhausted"] and not quota.snapshot()["general"]["exhausted"]


def test_transient_errors_retry_and_other_errors_do_not(ctx, workspace):
    replies = [httpx.Response(503), httpx.Response(200, json={"items": []})]
    client, _ = make(ctx, workspace, lambda r: replies.pop(0))
    assert client.channels(["UC1"]) == []
    client, _ = make(ctx, workspace, lambda r: httpx.Response(400, json={"error": {"message": "API key not valid"}}))
    with pytest.raises(YouTubeError, match="API key not valid"):
        client.ping()


def test_quota_is_atomic_across_threads_and_warns_once(ctx, workspace):
    warnings = []
    ctx.bus.on("quota.warning", lambda e: warnings.append(e.data))
    quota = QuotaTracker(ctx.db, workspace.id, 20, 100)

    def spend(_):
        try:
            quota.spend(Bucket.SEARCH)
            return True
        except QuotaExhausted:
            return False

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(spend, range(40))) == 20
    assert quota.snapshot()["search"]["used"] == 20
    assert [w["used"] for w in warnings] == [18]


def test_quota_resets_at_pacific_midnight(ctx, workspace):
    now = [datetime(2026, 3, 1, 7, 0, tzinfo=UTC)]
    quota = QuotaTracker(ctx.db, workspace.id, 1, 10, clock=lambda: now[0])
    quota.spend(Bucket.SEARCH)
    with pytest.raises(QuotaExhausted):
        quota.spend(Bucket.SEARCH)
    now[0] += timedelta(hours=1)
    quota.spend(Bucket.SEARCH)


def test_recent_videos_groups_by_channel(ctx, workspace):
    def handler(request):
        if request.url.path.endswith("playlistItems"):
            owner = request.url.params["playlistId"]
            if owner == "UU-gone":
                return httpx.Response(
                    404, json={"error": {"message": "nf", "errors": [{"reason": "playlistNotFound"}]}}
                )
            return httpx.Response(
                200, json={"items": [{"contentDetails": {"videoId": f"{owner}-{i}"}} for i in range(2)]}
            )
        ids = request.url.params["id"].split(",")
        return httpx.Response(
            200,
            json={
                "items": [
                    {
                        "id": i,
                        "snippet": {"title": i, "publishedAt": "2026-01-01T00:00:00Z", "defaultAudioLanguage": "en-US"},
                        "contentDetails": {"duration": "PT12M3S"},
                        "statistics": {"viewCount": "10"},
                    }
                    for i in ids
                ]
            },
        )

    client, quota = make(ctx, workspace, handler)
    channels = [
        ChannelData("a", "A", uploads_playlist="UU-a"),
        ChannelData("b", "B", uploads_playlist="UU-b"),
        ChannelData("c", "C", uploads_playlist="UU-gone"),
    ]
    videos = client.recent_videos(channels)
    assert [v.video_id for v in videos["a"]] == ["UU-a-0", "UU-a-1"] and videos["c"] == []
    assert videos["b"][0].duration_seconds == 723 and videos["b"][0].language == "en"
    assert quota.snapshot()["general"]["used"] == 4


@pytest.mark.parametrize(("value", "seconds"), [("PT59S", 59), ("PT1H2M3S", 3723), ("P1DT1S", 86401), ("bad", 0)])
def test_duration(value, seconds):
    assert parse_duration(value) == seconds


def test_contact_parsing_prefers_business_email():
    text = """Fan mail: me@fans.example
    Business inquiries: partners@studio.co  | joe [at] mgmt [dot] com
    Join https://discord.gg/AbC123 and https://twitter.com/intent/tweet?x=1 https://x.com/real_handle
    instagram.com/p/xyz https://instagram.com/my.gram  banner@2x.png noreply@site.com"""
    contacts = parse_contacts(text)
    assert contacts.email == "partners@studio.co"
    assert set(contacts.emails) == {"partners@studio.co", "me@fans.example", "joe@mgmt.com"}
    assert contacts.discord == "discord.gg/AbC123"
    assert (contacts.twitter, contacts.instagram) == ("real_handle", "my.gram")


@pytest.mark.parametrize("text", ["discord: cool.name", "Discord - @cool.name", "discord tag: cool.name"])
def test_discord_usernames(text):
    assert parse_contacts(text).discord == "cool.name"


def test_no_false_contacts():
    contacts = parse_contacts("Subscribe! Netflix.com/watch and box.com/files. Meet at noon dot today.")
    assert (contacts.emails, contacts.discord, contacts.twitter) == ([], "", "")


def test_collab_mentions_skip_emails_and_self():
    assert collab_mentions("with @OtherCreator and @me, mail a@b.com https://x.com/@nope", exclude="@Me") == [
        "@OtherCreator"
    ]


def test_metrics():
    now = utcnow()
    videos = [
        VideoData(
            str(i),
            "t",
            published_at=now - timedelta(days=7 * i),
            views=100,
            likes=4,
            comments=1,
            duration_seconds=30 if i == 0 else 600,
        )
        for i in range(4)
    ]
    m = compute_metrics(ChannelData("x", "X", subscribers=1000), videos)
    assert (m.avg_views, m.engagement_rate, m.view_sub_ratio, m.shorts_ratio) == (100, 0.05, 0.1, 0.25)
    assert m.uploads_per_week == pytest.approx(1.0) and not m.is_dead
    assert compute_metrics(ChannelData("x", "X"), []).is_dead


def test_shorts_detection():
    assert VideoData("a", "t", duration_seconds=45).is_short
    assert VideoData("a", "clip #Shorts", duration_seconds=150).is_short
    assert not VideoData("a", "t", duration_seconds=150).is_short
