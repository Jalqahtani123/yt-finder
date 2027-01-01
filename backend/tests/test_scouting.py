"""Integrity audit, fraud shield, competitors, lookalikes, graph and platform connectors."""

from __future__ import annotations

import io
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from helpers import FakeSource, FakeTranscripts, add_creator, channel, videos
from PIL import Image, ImageDraw
from sqlalchemy import select

from scoutos.agents.schemas import Candidate
from scoutos.core.clock import utcnow
from scoutos.core.images import dhash, distance, fetch_image
from scoutos.db.models import Competitor, Creator, CreatorLink, FraudEntry, Workspace
from scoutos.discovery import fraud, graph, integrity, lookalike
from scoutos.discovery.connectors import CONNECTORS, ConnectorError, run
from scoutos.discovery.metrics import compute_metrics
from scoutos.discovery.pipeline import Pipeline
from scoutos.learning.feedback import Action, Reason, grade, undo
from scoutos.youtube.contacts import parse_contacts


def candidate(uploads=None, comments=None, **overrides) -> Candidate:
    c = channel(1, **overrides)
    uploads = uploads if uploads is not None else videos(1)
    found = Candidate(c, uploads, compute_metrics(c, uploads), parse_contacts(c.description))
    found.comments = comments or []
    return found


def test_healthy_channel_is_verified():
    result = integrity.audit(candidate(comments=["loved the ending", "part two please", "great pacing", "that song"]))
    assert result == {"badge": "verified", "score": 100, "notes": []}


@pytest.mark.parametrize(
    ("changes", "note"),
    [
        ({"likes": 5, "comments": 1}, "like or comment"),
        ({"published_at": utcnow() - timedelta(days=120)}, "No upload in 120 days"),
    ],
)
def test_fake_or_dead_channels_are_suspected(changes, note):
    result = integrity.audit(
        candidate(videos(1, likes=5, comments=1, views=6000) if "likes" in changes else videos(1, **changes))
    )
    assert result["badge"] == "suspected"
    assert any(note in n for n in result["notes"])


def test_spam_and_foreign_comments_lower_trust():
    spam = ["Nice video!!!", "check my channel", "First", "sub for sub", "the lighthouse twist was so good"]
    assert "spam" in integrity.audit(candidate(comments=spam))["notes"][0]
    german = ["das war wirklich richtig gut gemacht", "bitte unbedingt mehr davon machen", "ich habe so gelacht heute",
              "wann kommt endlich der nächste teil"]  # fmt: skip
    notes = integrity.audit(candidate(comments=german), ["en"])["notes"]
    assert notes == ["Comments are mostly in de, but the creator speaks en"]


def picture(shift: int = 0, flat: bool = False) -> Image.Image:
    image = Image.new("RGB", (200, 200), "#224466")
    if not flat:
        draw = ImageDraw.Draw(image)
        for i in range(6):
            draw.ellipse((i * 30 + shift, i * 20, i * 30 + 70 + shift, i * 20 + 60), fill=(40 * i, 255 - 40 * i, 90))
    return image


def test_avatar_hash_survives_small_edits_and_ignores_flat_images():
    assert distance(dhash(picture()), dhash(picture(2).resize((88, 88)))) <= fraud.AVATAR_DISTANCE
    assert dhash(picture(flat=True)) == ""


def test_images_come_only_from_platform_hosts():
    requested = []

    def handler(request):
        requested.append(request.url.host)
        out = io.BytesIO()
        picture().save(out, "PNG")
        return httpx.Response(200, content=out.getvalue())

    http = httpx.Client(transport=httpx.MockTransport(handler))
    assert fetch_image(http, "https://i.ytimg.com/a.png") is not None
    for url in ("http://i.ytimg.com/a.png", "https://169.254.169.254/x", "https://ytimg.com.attacker.example/a.png"):
        assert fetch_image(http, url) is None
    assert requested == ["i.ytimg.com"]


def test_ban_blocks_every_fingerprint_and_undo_releases(ctx, workspace):
    fraud.listen(ctx)
    with ctx.db.session() as s:
        creator = add_creator(s, workspace.id, email="deals@fakefarm.example", emails=["deals@fakefarm.example"])
        grade(s, workspace, creator, Action.BAN, Reason.LOW_QUALITY_OR_DEAD)
        creator_id = creator.id
    source = FakeSource([channel(2, description="Business: new@fakefarm.example")])
    ctx.transcript_factory = lambda *_: FakeTranscripts()
    result = Pipeline(ctx, workspace, source).evaluate_ids(["UC0002"])
    with ctx.db.session() as s:
        blocked = s.scalars(select(Creator).filter_by(platform_id="UC0002")).one()
        assert (result.filtered, blocked.status) == (1, "filtered")
        assert blocked.filtered_reason.startswith("Matches a blacklisted domain")
        undo(s, workspace, s.get(Creator, creator_id))
    with ctx.db.session() as s:
        assert s.scalars(select(FraudEntry)).all() == []


def test_domain_shared_with_an_approved_creator_is_not_blacklisted(ctx, workspace):
    with ctx.db.session() as s:
        add_creator(s, workspace.id, 1, email="a@agency.example", status="approved")
        bad = add_creator(s, workspace.id, 2, email="b@agency.example")
        fraud.blacklist(s, bad, "x")
        kinds = set(s.scalars(select(FraudEntry.kind)))
    assert kinds == {"handle", "email"}


def test_competitor_promotion_is_tagged_and_boosted(ctx, workspace):
    ctx.transcript_factory = lambda *_: FakeTranscripts()
    with ctx.db.session() as s:
        s.add(Competitor(workspace_id=workspace.id, name="Rival", domains=["rival.example"], keywords=[]))
    clean, sponsored = channel(1), channel(2)
    uploads = {"UC0001": videos(1, description="see arrival.example"), "UC0002": videos(2)}
    uploads["UC0002"][3].description = "Sponsored by https://www.rival.example/deal"
    Pipeline(ctx, workspace, FakeSource([clean, sponsored], uploads)).evaluate_ids(["UC0001", "UC0002"])
    with ctx.db.session() as s:
        first, second = (s.scalars(select(Creator).filter_by(platform_id=i)).one() for i in ("UC0001", "UC0002"))
        assert (first.source_type, first.competitor_id) == ("search", None)
        assert second.source_type == "competitor_match" and second.competitor_id
        assert second.promo_score > first.promo_score


def test_approval_expands_to_featured_and_mentioned_channels(ctx, workspace):
    ctx.transcript_factory = lambda *_: FakeTranscripts()
    source = FakeSource([channel(2), channel(3), channel(4)])
    source.featured = {"UC0001": ["UC0002"]}
    ctx.source_factory = lambda *_: source
    with ctx.db.session() as s:
        creator = add_creator(s, workspace.id, 1, status="approved")
        creator.videos[0].description = "With @quietpixel3, and mail me at sam@quietpixel4.example"
        creator_id = creator.id
    result = lookalike.expand(ctx, workspace, creator_id, False, lambda: False)
    assert result.queued == 2
    with ctx.db.session() as s:
        found = s.scalars(select(Creator).where(Creator.source_type == "lookalike")).all()
        assert {c.platform_id for c in found} == {"UC0002", "UC0003"}
        assert {(link.kind, bool(link.target_id)) for link in s.scalars(select(CreatorLink))} == {
            ("featured", True),
            ("mention", True),
        }
        clusters = graph.network(s, workspace.id)["clusters"]
        assert len(clusters) == 1 and len(clusters[0]["members"]) == 3 and clusters[0]["approved"] == 1
    assert lookalike.expand(ctx, workspace, creator_id, False, lambda: False) is None  # crawled once


def platform_http(replies: dict[str, object], seen: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = next((v for k, v in replies.items() if k in str(request.url)), None)
        return httpx.Response(404) if body is None else httpx.Response(200, json=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


TWITCH = {
    "oauth2/token": {"access_token": "app-token"},
    "search/channels": {"data": [{"id": "77", "broadcaster_language": "en"}, {"id": "78", "broadcaster_language": "de"}]},
    "helix/users": {
        "data": [{"id": "77", "login": "quietpixel1", "display_name": "QuietPixel1", "description": "Cozy indie games"}]
    },
    "channels/followers": {"total": 9000},
    "helix/videos": {
        "data": [
            {"id": "5", "title": "Indie night", "duration": "3h2m1s", "view_count": 900, "language": "en",
             "published_at": utcnow().isoformat(), "thumbnail_url": ""}
        ]
    },
}  # fmt: skip


def test_twitch_profile_joins_queue_and_links_to_the_same_person(ctx, workspace):
    seen: list[httpx.Request] = []
    ctx.http = platform_http(TWITCH, seen)
    with ctx.db.session() as s:
        ctx.store.save(s, workspace.id, "twitch", {"client_id": "id", "client_secret": "secret"})
    assert run(ctx, workspace, "twitch", lambda: False) == 1
    assert seen[-1].headers["authorization"] == "Bearer app-token"
    with ctx.db.session() as s:
        creator = s.scalars(select(Creator)).one()
        assert (creator.platform, creator.subscribers, creator.integrity_badge) == ("twitch", 9000, "needs_review")
        assert creator.videos[0].duration_seconds == 3 * 3600 + 121

    # The same handle on YouTube is recognised, so the person is not pitched twice.
    ctx.transcript_factory = lambda *_: FakeTranscripts()
    assert Pipeline(ctx, workspace, FakeSource([channel(1)])).evaluate_ids(["UC0001"]).filtered == 1
    with ctx.db.session() as s:
        twitch, youtube = s.scalars(select(Creator).order_by(Creator.id)).all()
        assert youtube.person_key == twitch.person_key != ""
        assert "Same person as QuietPixel1 on Twitch" in youtube.filtered_reason


def test_kick_and_tiktok_map_public_data(workspace):
    kick = {
        "oauth/token": {"access_token": "t"},
        "categories": {"data": [{"id": 3, "name": "Indie"}]},
        "livestreams": {"data": [{"broadcaster_user_id": 9, "slug": "nightowl", "stream_title": "Late game",
                                  "viewer_count": 140, "language": "en", "started_at": utcnow().isoformat()}]},
        "channels": {"data": [{"broadcaster_user_id": 9, "channel_description": "mail: a@nightowl.example"}]},
    }  # fmt: skip
    found = CONNECTORS["kick"]({"client_id": "a", "client_secret": "b"}, platform_http(kick, [])).discover(workspace)
    assert (found[0].channel.url, found[0].videos[0].views) == ("https://kick.com/nightowl", 140)
    tiktok = {
        "oauth/token": {"access_token": "t"},
        "video/query": {"data": {"videos": [{"id": 1, "username": "tinygames", "create_time": 1_790_000_000,
                                             "view_count": 5000, "like_count": 400, "region_code": "US"}]}},
        "user/info": {"data": {"display_name": "Tiny Games", "follower_count": 12_000}},
    }  # fmt: skip
    seen: list[httpx.Request] = []
    connector = CONNECTORS["tiktok"]({"client_key": "a", "client_secret": "b"}, platform_http(tiktok, seen))
    profile = connector.discover(workspace)[0]
    assert (profile.channel.title, profile.channel.subscribers) == ("Tiny Games", 12_000)
    assert b"client_key=a" in seen[0].content


def test_connector_errors_are_readable(workspace):
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(401)))
    with pytest.raises(ConnectorError, match="Twitch refused the request"):
        CONNECTORS["twitch"]({"client_id": "a", "client_secret": "b"}, http).discover(workspace)


def test_scouting_api(admin: TestClient):
    bad = admin.post("/api/competitors", json={"name": "Rival"})
    assert bad.status_code == 422
    made = admin.post("/api/competitors", json={"name": "Rival", "domains": ["https://www.rival.example/x"]}).json()
    assert made["domains"] == ["rival.example"]
    assert admin.post(f"/api/competitors/{made['id']}/scan").status_code == 409  # no YouTube key yet
    campaign = admin.post("/api/campaigns", json={"name": "Spring", "keywords": ["cozy games", "cozy games"]}).json()
    assert (campaign["keywords"], campaign["searches"]) == (["cozy games"], 1)
    backwards = {"name": "x", "starts_on": "2026-05-02", "ends_on": "2026-05-01"}
    assert admin.post("/api/campaigns", json=backwards).status_code == 422
    entry = admin.post("/api/fraud", json={"kind": "domain", "value": "https://www.bad.example/a"}).json()
    assert entry["value"] == "bad.example"
    assert admin.post("/api/fraud", json={"kind": "domain", "value": "bad.example"}).status_code == 409
    assert admin.delete(f"/api/fraud/{entry['id']}").status_code == 204
    assert admin.post(f"/api/fraud/{entry['id']}/restore").json() == entry  # the same entry, not a new one
    assert admin.get("/api/fraud").json() == [entry]
    assert admin.post(f"/api/fraud/{entry['id']}/restore").status_code == 404  # only once
    admin.delete(f"/api/fraud/{entry['id']}")
    admin.post("/api/fraud", json={"kind": "domain", "value": "bad.example"})
    assert admin.post(f"/api/fraud/{entry['id']}/restore").status_code == 409  # someone added it again by hand
    assert admin.get("/api/network").json() == {"clusters": [], "edges": []}
    assert admin.patch("/api/settings", json={"connectors": {"twitch": True}}).status_code == 409
    saved = admin.patch("/api/settings", json={"alerts": {"threshold": 90}, "vision_scoring_enabled": True}).json()
    assert saved["alerts"]["threshold"] == 90 and saved["alerts"]["quota"] and saved["vision_scoring_enabled"]
    assert admin.patch("/api/settings", json={"profile": {"min_subscribers": 10**9}}).status_code == 422


def test_demo_approval_triggers_expansion(demo: TestClient):
    creator = demo.get("/api/creators").json()["items"][0]
    demo.post(f"/api/creators/{creator['id']}/feedback", json={"action": "strong_approve"})
    ctx = demo.app.state.ctx

    def linked() -> int:
        with ctx.db.session() as s:
            assert s.scalars(select(Workspace)).one()
            return len(s.scalars(select(CreatorLink).filter_by(source_id=creator["id"], crawled=True)).all())

    import time

    deadline = time.monotonic() + 8
    while not linked() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert linked() >= 3
