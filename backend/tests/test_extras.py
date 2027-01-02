"""Saved views, snoozing, the digest, and what the audit log and failed runs say."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from helpers import add_creator
from sqlalchemy import select
from test_leads import viewer

from scoutos.core.clock import utcnow
from scoutos.db.models import ActivityLog, AuditLog, Creator, PluginRun, Workspace
from scoutos.discovery.engine import ScoutEngine
from scoutos.leads import snooze
from scoutos.plugins.service import problem_of
from scoutos.youtube.client import YouTubeError


def view(number: int, **more) -> dict:
    return {"id": f"view-{number}", "name": f"View {number}", "query": f"min_score={number}"} | more


def save(client: TestClient, *views: dict):
    return client.put("/api/settings/saved-views", json={"views": list(views)})


# Saved views -----------------------------------------------------------------------------


def test_views_are_kept_in_order_for_everyone(admin):
    assert admin.get("/api/settings/saved-views").json() == {"views": []}
    wanted = [view(2, name="  Madrid   cafes ", query="type=place&city=Madrid&tag=a&tag=b"), view(1)]
    assert save(admin, *wanted).json()["views"][0]["name"] == "Madrid cafes"
    kept = admin.get("/api/settings/saved-views").json()["views"]
    assert [v["query"] for v in kept] == ["type=place&city=Madrid&tag=a&tag=b", "min_score=1"]
    assert admin.patch("/api/settings", json={"min_queue_score": 40}).status_code == 200
    assert admin.get("/api/settings/saved-views").json()["views"] == kept  # other settings leave them alone
    viewer(admin)
    assert admin.get("/api/settings/saved-views").json()["views"] == kept
    assert save(admin).status_code == 403


def test_a_view_holds_nothing_but_filters(admin):
    answer = save(admin, view(1, query="tab=approved&redirect=https://evil.example&creator=5"))
    assert answer.json()["views"][0]["query"] == "tab=approved"
    for bad in (view(1, query="creator=5"), view(1, name="   "), view(1, id="../x"), view(1, name="x" * 41)):
        assert save(admin, bad).status_code == 422
    assert save(admin, view(1), view(2, name="VIEW 1")).status_code == 422
    assert save(admin, *(view(n) for n in range(20))).status_code == 200
    assert save(admin, *(view(n) for n in range(21))).status_code == 422


# Snoozing --------------------------------------------------------------------------------


def test_ten_in_the_morning_where_the_lead_is():
    friday = datetime(2027, 3, 12, 23, 30, tzinfo=UTC)
    assert snooze.until("tomorrow", "Europe/Madrid", friday) == datetime(2027, 3, 14, 9, tzinfo=UTC)  # Saturday there
    assert snooze.until("next_monday", "America/New_York", friday) == datetime(2027, 3, 15, 14, tzinfo=UTC)
    # The clocks change on the 14th in New York, and it is still ten o'clock.
    for preset in ("tomorrow", "three_days", "next_monday"):
        local = snooze.until(preset, "America/New_York", friday).astimezone(ZoneInfo("America/New_York"))
        assert (local.hour, local.minute) == (10, 0) and local > friday
    monday = datetime(2027, 3, 15, 12, tzinfo=UTC)
    assert snooze.until("next_monday", "UTC", monday).date() == datetime(2027, 3, 22).date()  # never today


def test_an_unknown_country_uses_the_clock_of_whoever_asks():
    assert snooze.zone_for("JP", "Europe/Lisbon") == "Asia/Tokyo"
    assert snooze.zone_for("", "Europe/Lisbon") == "Europe/Lisbon"
    assert snooze.zone_for("", "Not/AZone") == snooze.zone_for("XX") == "UTC"


@pytest.fixture
def lead(admin: TestClient):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        made = add_creator(s, s.scalars(select(Workspace)).one().id, status="pending", country="PT").id
    return admin, ctx, made


def queue(client: TestClient, **more) -> list[int]:
    return [item["id"] for item in client.get("/api/creators", params={"status": "pending", **more}).json()["items"]]


def test_a_snoozed_lead_leaves_and_comes_back(lead):
    client, ctx, i = lead
    answer = client.post("/api/snooze", json={"creator_id": i, "preset": "three_days"}).json()
    assert answer["timezone"] == "Europe/Lisbon" and answer["before"] is None
    assert queue(client) == [] and queue(client, snoozed=True) == [i]
    assert client.get("/api/creators").json()["counts"] == {"pending": 0, "snoozed": 1}
    assert client.get("/api/badges").json()["pending"] == 0
    later = client.post("/api/snooze", json={"creator_id": i, "preset": "tomorrow"}).json()
    assert later["before"] == answer["until"]
    client.post("/api/snooze", json={"creator_id": i, "until": later["before"]})  # Undo of the second one
    with ctx.db.session() as s:
        assert s.get_one(Creator, i).snoozed_until.isoformat() == answer["until"]
        assert snooze.wake_due(s) == 0
        assert snooze.wake_due(s, utcnow() + timedelta(days=5)) == 1
    with ctx.db.session() as s:
        assert s.get_one(Creator, i).snoozed_until is None
        assert "Back in the queue" in s.scalars(select(ActivityLog).order_by(ActivityLog.id.desc())).first().message
    assert queue(client) == [i]
    kinds = [e["type"] for e in client.get(f"/api/creators/{i}/timeline").json()["items"]]
    assert kinds.count("snoozed") == 3


def test_what_cannot_be_snoozed(lead):
    client, _, i = lead
    far = (utcnow() + timedelta(days=500)).isoformat()
    assert client.post("/api/snooze", json={"creator_id": i, "until": far}).status_code == 422
    assert client.post("/api/snooze", json={"creator_id": i, "until": "2027-05-05T10:00:00"}).status_code == 422
    assert client.post("/api/snooze", json={"creator_id": i, "preset": "someday"}).status_code == 422
    client.post(f"/api/creators/{i}/feedback", json={"action": "approve"})
    assert client.post("/api/snooze", json={"creator_id": i, "preset": "tomorrow"}).status_code == 409
    viewer(client)
    assert client.post("/api/snooze", json={"creator_id": i, "preset": "tomorrow"}).status_code == 403


# The digest, the log and failures --------------------------------------------------------


def test_the_digest_covers_a_week_or_a_month(demo):
    week, month = (demo.get(f"/api/digest?days={days}").json()["markdown"] for days in (7, 30))
    assert ": week to " in week and ": 30 days to " in month
    for words in (
        "creators found",
        " reviewed: ",
        "Best search: ",
        "Most useful learned rule: ",
        "first emails",
        "Promo links: ",
    ):
        assert words in month, words
    file = demo.get("/api/digest?days=30&format=markdown")
    assert file.headers["content-type"].startswith("text/markdown") and file.text == month
    assert "scoutos-digest-" in file.headers["content-disposition"]
    assert demo.get("/api/digest?days=365").status_code == 422


def test_the_log_says_what_it_was_before(lead):
    client, ctx, i = lead
    client.post(f"/api/creators/{i}/feedback", json={"action": "approve"})
    client.patch(f"/api/outreach/{i}/stage", json={"stage": "declined"})
    with ctx.db.session() as s:
        found = {row.action: row.detail for row in s.scalars(select(AuditLog))}
    assert found["creator.approve"]["was"] == {"status": "pending"} and found["creator.approve"]["status"] == "approved"
    assert found["creator.approve"]["title"]
    assert found["outreach.stage"]["was"] == {"stage": "approved"} and found["outreach.stage"]["stage"] == "declined"


@pytest.mark.parametrize(
    ("status", "message", "problem"),
    [
        ("failed", "The map server is busy. Try again in a few minutes, or use a smaller radius", "busy"),
        ("failed", "nominatim.openstreetmap.org answered 429", "busy"),
        ("failed", "Say where to look: a town, or a point on the map", None),
        ("done", "Found 504 places", None),
    ],
)
def test_a_busy_map_server_is_told_apart(status, message, problem):
    assert problem_of(PluginRun(status=status, message=message)) == problem


def test_a_refused_youtube_key_is_remembered_until_it_works(ctx, workspace):
    engine = ScoutEngine(ctx)

    def refused():
        raise YouTubeError("API key not valid", 403, "forbidden")

    engine._guarded(workspace.id, refused)
    assert engine.problems == {workspace.id: "refused"}
    engine._guarded(workspace.id, lambda: None)
    assert engine.problems == {}


def test_a_trend_says_what_it_rests_on(demo):
    for kind in ("creator", "place"):
        rows = demo.get(f"/api/learning?entity_type={kind}").json()["trends"]
        for at, row in enumerate(rows[6:], 6):
            assert row["reviewed"] == sum(day["approved"] + day["punished"] for day in rows[at - 6 : at + 1])
            assert (row["precision"] is None) == (row["reviewed"] < 3)


def test_the_quota_can_be_read_alone(admin):
    answer = admin.get("/api/quota").json()
    assert set(answer) == {"search", "general", "resets_at"} and answer["search"]["limit"] == 100
