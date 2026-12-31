"""Briefs, promo guard, telemetry, attribution, budget, waves, backups, digest and roles."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest
from conftest import PASSWORD
from fastapi.testclient import TestClient
from helpers import FakeSource, add_creator, channel, videos
from sqlalchemy import select

from scoutos.db.models import AIFeedbackRule, Campaign, PromoCampaign, SystemState, TelemetryEvent, Workspace
from scoutos.ops.backup import backups, create_backup
from scoutos.ops.digest import build
from scoutos.ops.scheduler import Scheduler
from scoutos.promo import telemetry
from scoutos.promo.attribution import learn_traits, results
from scoutos.promo.booking import book, tracking_url
from scoutos.promo.brief import to_markdown, to_pdf
from scoutos.promo.budget import pacing, plan
from scoutos.promo.guard import link_present, run_checks, set_live, video_id

NOW = datetime(2026, 5, 6, 12, 0, tzinfo=UTC)


def booked(s, workspace, number=1, price=100.0, **creator) -> PromoCampaign:
    row = add_creator(s, workspace.id, number, status="approved", stage="approved", **creator)
    return book(s, workspace, row, price=price)


def test_booking_creates_a_unique_code_and_link(ctx, workspace):
    with ctx.db.session() as s:
        s.get_one(Workspace, workspace.id).product_url = "https://lantern.example/play?utm=x"
    with ctx.db.session() as s:
        workspace = s.get_one(Workspace, workspace.id)
        a, b = booked(s, workspace, 1), booked(s, workspace, 2, handle="@quietpixel1")
        assert (a.tracking_code, b.tracking_code) == ("QUIETPIXEL1", "QUIETPIXEL12")
        assert a.tracking_url == "https://lantern.example/play?utm=x&ref=QUIETPIXEL1"
        assert a.creator.stage == "booked" and a.share_token != b.share_token
    assert tracking_url("https://a.example?ref=OLD", "NEW") == "https://a.example/?ref=NEW"


def test_brief_as_markdown_and_pdf(ctx, workspace):
    with ctx.db.session() as s:
        promo = booked(s, workspace, country="JP", title="Kōhai Plays “おはよう”")
        promo.drop_at = NOW
        text, pdf = to_markdown(workspace, promo), to_pdf(workspace, promo)
    assert "12:00 UTC (Wednesday 21:00 in Asia/Tokyo)" in text and "QUIETPIXEL1" in text and "$100" in text
    assert text.count("\n- ") >= 8 and pdf.startswith(b"%PDF") and len(pdf) > 1500


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/watch?v=abcDEF12345&t=3", "abcDEF12345"),
        ("youtu.be/abcDEF12345?si=x", "abcDEF12345"),
        ("https://youtube.com/shorts/abcDEF12345", "abcDEF12345"),
        ("https://evil.example/watch?v=abcDEF12345", ""),
        ("https://www.youtube.com/@name", ""),
    ],
)
def test_video_addresses(url, expected):
    assert video_id(url) == expected


def test_link_detection_needs_a_whole_code():
    promo = PromoCampaign(tracking_code="ALEX", tracking_url="https://www.play.example/?ref=ALEX")
    assert link_present(promo, "Join with code alex!") and link_present(promo, "play.example/?ref=ALEX")
    assert not link_present(promo, "Edited by Alexander")


def test_guard_alerts_when_the_link_goes_and_when_the_video_goes(ctx, workspace):
    upload = videos(1, 1, video_id="vid-000001", published_at=NOW)[0]
    upload.description = "Use code QUIETPIXEL1"
    source = FakeSource([channel(1)], {"UC0001": [upload]})
    ctx.source_factory = lambda *_: source
    alerts = []
    ctx.bus.on("promo.alert", lambda e: alerts.append(e.data["body"]))
    with ctx.db.session() as s:
        promo_id = booked(s, workspace).id
    set_live(ctx, workspace, promo_id, "https://youtu.be/vid-000001", NOW + timedelta(minutes=5))
    assert run_checks(ctx, workspace, NOW + timedelta(minutes=30)) == 0
    assert run_checks(ctx, workspace, NOW + timedelta(hours=1)) == 1 and alerts == []
    upload.description = "Thanks for watching"
    assert run_checks(ctx, workspace, NOW + timedelta(hours=25)) == 1
    source.uploads = {}
    assert run_checks(ctx, workspace, NOW + timedelta(days=31)) == 1
    assert alerts == [
        "The tracking link or code is no longer in the description.",
        "The video was deleted or made private.",
    ]
    with ctx.db.session() as s:
        promo = s.get(PromoCampaign, promo_id)
        assert [x.status for x in promo.snapshots] == ["ok", "missing_link", "missed", "gone"]
        assert (promo.guard_status, promo.status) == ("alert", "completed")


def events(ctx, workspace, *items) -> dict:
    with ctx.db.session() as s:
        return telemetry.ingest(s, ctx.crypto, workspace, [telemetry.EventIn(**i) for i in items])


def test_telemetry_is_idempotent_and_stores_no_user_ids(ctx, workspace):
    with ctx.db.session() as s:
        booked(s, workspace)
    join = {"event": "signup", "code": "quietpixel1.play.example.com:25565", "user_id": "steam:42"}
    assert events(ctx, workspace, join, join) == {"received": 2, "stored": 1, "matched": 2}
    sale = {"event": "revenue", "code": "QUIETPIXEL1", "value": 5, "event_id": "order-1"}
    assert events(ctx, workspace, sale)["stored"] == 1 and events(ctx, workspace, sale)["stored"] == 0
    assert events(ctx, workspace, {**join, "code": "nobody"})["matched"] == 0
    with ctx.db.session() as s:
        assert all(e.user_hash != "42" and "steam" not in e.user_hash for e in s.scalars(select(TelemetryEvent)))
    for bad in ({"event": "revenue", "code": "A", "value": 5}, {"event": "signup", "code": "A"}):
        with pytest.raises(ValueError, match="needs"):
            telemetry.EventIn(**bad)


def test_true_cost_per_retained_user_and_learned_traits(ctx, workspace):
    with ctx.db.session() as s:
        codes = [
            booked(s, workspace, n, 100, subscribers=8_000 if n < 3 else 300_000).tracking_code for n in range(1, 5)
        ]
    for index, code in enumerate(codes):
        for user in range(20):
            kinds = ["signup"] + (["retained_d7"] if user < (10 if index < 2 else 2) else [])
            events(ctx, workspace, *({"event": k, "code": code, "user_id": str(user)} for k in kinds))
    with ctx.db.session() as s:
        rows = results(s, workspace)
        assert [r["cost_per_retained"] for r in rows] == [10, 10, 50, 50]
        assert learn_traits(s, workspace) >= 1 and learn_traits(s, workspace) == 0
        rule = s.scalars(select(AIFeedbackRule).filter_by(kind="trait")).first()
        assert rule.description == (
            "Prefer channels with under 20K subscribers: $10 per retained player, against $50 elsewhere (2 promos)"
        )
        tiers = {t["tier"]: t["share"] for t in plan(s, workspace, 1000)["tiers"]}
        assert tiers["micro"] > 25 and tiers["anchor"] < 40 and sum(tiers.values()) == 100


def test_budget_plan_stays_inside_the_budget(ctx, workspace):
    with ctx.db.session() as s:
        for n in range(1, 30):
            add_creator(
                s, workspace.id, n, status="approved", stage="approved", avg_views=2000 * n, subscribers=9000 * n
            )
        result = plan(s, workspace, 2500)
        assert 0 < result["planned"] <= 2500 and result["planned"] + result["left"] == 2500
        assert all(t["creators"] for t in result["tiers"])


def test_pacing(ctx, workspace):
    with ctx.db.session() as s:
        c = Campaign(workspace_id=workspace.id, name="May", budget=1000, starts_on=NOW.date(), ends_on=NOW.date() + timedelta(days=9))  # fmt: skip
        s.add(c)
        s.flush()
        assert pacing(s, workspace, NOW.date())[0]["state"] == "on_pace"
        assert pacing(s, workspace, NOW.date() + timedelta(days=5))[0]["state"] == "behind"
        booked(s, workspace, price=1200).campaign_id = c.id
        s.flush()
        assert pacing(s, workspace, NOW.date())[0]["state"] == "over_budget"


def test_promo_api(demo: TestClient):
    pick = next(i for i in demo.get("/api/outreach").json()["items"] if i["stage"] == "replied")
    body = {"creator_id": pick["id"], "price": 250, "drop_at": "2027-05-01T17:00:00Z", "tracking_code": "spring go"}
    promo = demo.post("/api/promos", json=body).json()
    assert promo["tracking_code"] == "SPRINGGO"
    assert demo.get(f"/api/outreach/{pick['id']}").json()["creator"]["stage"] == "booked"
    wave = {"name": "W", "drop_at": "2027-06-01T17:00:00Z", "stagger_minutes": 45, "promo_ids": [promo["id"]]}
    made = demo.post("/api/waves", json=wave).json()
    assert made["slots"][0]["drop_at"].startswith("2027-06-01T17:00")
    renamed = demo.patch(f"/api/promos/{promo['id']}", json={"tracking_code": "summer", "notes": "Wear the hat"}).json()
    assert renamed["tracking_url"].endswith("ref=SUMMER") and renamed["price"] == 250
    demo.cookies.clear()  # the creator opens the brief without an account
    shared = demo.get(f"/api/briefs/{promo['share_token']}").json()
    assert shared["notes"] == "Wear the hat" and len(shared["hooks"]) == 3 and "share_token" not in shared
    assert demo.get(f"/api/briefs/{promo['share_token']}/download?format=pdf").content.startswith(b"%PDF")
    assert demo.get("/api/briefs/short").status_code == 404
    assert demo.get("/api/promos").status_code == 401


def test_telemetry_endpoint_needs_the_key(admin: TestClient):
    key = admin.get("/api/telemetry/key").json()["key"]
    event = {"event": "signup", "code": "ABC", "user_id": "u1"}
    admin.cookies.clear()
    assert admin.post("/api/telemetry/event", json=event).status_code == 401
    headers = {"X-ScoutOS-Key": key, "Origin": "https://shop.example"}
    assert admin.post("/api/telemetry/event", json=event, headers=headers).json()["stored"] == 1
    assert admin.post("/api/telemetry/event", json=[event, event], headers=headers).json()["stored"] == 0


# Operations ------------------------------------------------------------------------


def test_backups_are_complete_and_rotate(ctx, workspace):
    create_backup(ctx, NOW - timedelta(days=15))
    create_backup(ctx, NOW - timedelta(days=13))
    latest = create_backup(ctx, NOW)
    assert [b["created_at"][:10] for b in backups(ctx)] == ["2026-05-06", "2026-04-23"]
    copy = sqlite3.connect(ctx.settings.backup_dir / latest["name"])
    assert copy.execute("SELECT name FROM workspaces").fetchone() == ("Test",)
    copy.close()


def test_digest_reads_well(demo: TestClient):
    ctx = demo.app.state.ctx
    with ctx.db.session() as s:
        text = build(s, s.scalars(select(Workspace)).one())
    assert "## Scouting" in text and "per retained player" in text and "## Needs attention" in text


def test_scheduler_runs_each_job_once_per_period_and_survives_failures(ctx, workspace, monkeypatch):
    ran = []
    monkeypatch.setattr("scoutos.ops.scheduler.run_checks", lambda *a: 1 / 0)
    monkeypatch.setattr("scoutos.ops.scheduler.create_backup", lambda *a: ran.append("backup"))
    ctx.services["browser"] = type("B", (), {"purge": lambda self: ran.append("purge")})()
    ctx.services["notifier"] = type("N", (), {"send": lambda self, w, kind, n: ran.append(kind)})()
    scheduler, sunday = Scheduler(ctx), datetime(2026, 5, 10, 9, 5, tzinfo=UTC)
    scheduler.tick(sunday)
    scheduler.tick(sunday + timedelta(minutes=1))
    assert sorted(ran) == ["backup", "digest", "purge"]
    with ctx.db.session() as s:
        assert s.get(SystemState, f"reported:guard:{workspace.id}")


def test_roles_are_enforced_and_actions_are_audited(admin: TestClient):
    for name, role in (("rita", "REVIEWER"), ("vic", "READ_ONLY")):
        assert (
            admin.post("/api/auth/users", json={"username": name, "password": PASSWORD, "role": role}).status_code
            == 201
        )
    backup = admin.post("/api/backups").json()["name"]
    assert admin.get(f"/api/backups/{backup}").content.startswith(b"SQLite format 3")
    assert admin.get("/api/backups/..%2Fscoutos.db").status_code == 404
    actions = [e["action"] for e in admin.get("/api/audit").json()["items"]]
    assert actions[:2] == ["backup.download", "backup.create"] and "user.create" in actions
    assert admin.get("/api/system/diagnostics").json()["switches"]["dry_run"] is True
    admin_only = [("get", "/api/backups"), ("get", "/api/audit"), ("get", "/api/telemetry/key"), ("get", "/api/auth/users"),
                  ("get", "/api/system/diagnostics")]  # fmt: skip
    writes = [("post", "/api/campaigns", {"name": "x"}), ("post", "/api/outreach/dnc", {"value": "a@b.example"})]
    for name, may_write in (("rita", True), ("vic", False)):
        admin.cookies.clear()
        assert admin.post("/api/auth/login", json={"username": name, "password": PASSWORD}).status_code == 200
        assert all(getattr(admin, m)(u).status_code == 403 for m, u in admin_only)
        assert all((getattr(admin, m)(u, json=b).status_code < 300) is may_write for m, u, b in writes)
        assert admin.get("/api/outreach").status_code == 200
