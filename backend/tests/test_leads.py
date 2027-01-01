"""What every lead has in common: where its score comes from, its history, filters, the funnel, notes and tags."""

from __future__ import annotations

import random
from datetime import timedelta

import pytest
from conftest import PASSWORD
from fastapi.testclient import TestClient
from helpers import add_creator, channel, videos
from sqlalchemy import select, text

from scoutos.agents.breakdown import creator_parts, settle
from scoutos.agents.heuristics import heuristic_committee
from scoutos.agents.schemas import Candidate
from scoutos.core.clock import utcnow
from scoutos.db import search_index
from scoutos.db.models import (
    AIFeedbackRule,
    BrowserSession,
    Creator,
    Entity,
    LeadNote,
    OutreachMessage,
    PromoCampaign,
    PromoSnapshot,
    Workspace,
)
from scoutos.discovery.metrics import compute_metrics
from scoutos.discovery.pipeline import Pipeline
from scoutos.entities.schemas import EntityDraft
from scoutos.entities.scoring import Taste, by_rules, entity_parts, take_points
from scoutos.youtube.contacts import parse_contacts


@pytest.fixture
def lead(admin: TestClient):
    """One creator to review, with the API client and its database."""
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        workspace = s.scalars(select(Workspace)).one()
        creator_id = add_creator(s, workspace.id, status="pending").id
    return admin, ctx, creator_id


def viewer(client: TestClient) -> None:
    """Go on as someone who may only look."""
    user = {"username": "viewer", "password": "another-long-one", "role": "READ_ONLY"}
    assert client.post("/api/auth/users", json=user).status_code in (200, 201)
    client.post("/api/auth/logout")
    login = {"username": "viewer", "password": "another-long-one"}
    assert client.post("/api/auth/login", json=login).status_code == 200


# What a score is made of -----------------------------------------------------------


def test_shown_points_always_add_up_to_the_score(workspace):
    rng = random.Random(4)
    for number in range(120):
        found = channel(number, country=rng.choice(["US", "BR", ""]), language=rng.choice(["en", "de", ""]))
        uploads = videos(number, rng.randint(0, 9))
        for upload in uploads:
            upload.duration_seconds, upload.views = rng.choice([30, 900]), rng.randint(0, 90_000)
            upload.likes, upload.comments = rng.randint(0, 9000), rng.randint(0, 900)
        metrics = compute_metrics(found, uploads)
        candidate = Candidate(found, uploads, metrics, parse_contacts(rng.choice(["", found.description])))
        candidate.competitor = rng.choice(["", "Rival"])
        committee = heuristic_committee(candidate, workspace)
        row = Creator(
            ai_score=committee.closer.ai_score,
            committee=committee.model_dump(),
            view_sub_ratio=metrics.view_sub_ratio,
            engagement_rate=metrics.engagement_rate,
            competitor_id=1 if candidate.competitor else None,
        )
        parts = creator_parts(row)
        assert sum(p["points"] for p in parts) == row.ai_score, (number, parts)
        assert {"niche", "language", "region", "reach"} <= {p["key"] for p in parts}


def test_an_ai_gives_marks_and_no_committee_gives_nothing():
    committee = {
        "scout": {"niche_score": 80, "language_score": 90, "region_score": 70, "strengths": [], "summary": ""},
        "auditor": {"risk_score": 12, "objections": [], "summary": ""},
        "closer": {"ai_score": 82, "promo_score": 64},
        "mode": "llm",
        "adjustments": [{"rule": "Skip channels that mention “x”", "points": -15}],
    }
    parts = creator_parts(Creator(ai_score=67, promo_score=64, committee=committee))
    assert [(p["key"], p["points"]) for p in parts] == [
        ("niche", 80), ("language", 90), ("region", 70), ("promo", 64), ("risk", -12), ("rule", -15),
    ]  # fmt: skip
    assert creator_parts(Creator(ai_score=0, committee={})) == []


def test_rounding_and_limits():
    thirds = [{"key": k, "points": 33.4, "of": 40} for k in "abc"]
    assert [p["points"] for p in settle(thirds, 100)] == [34, 33, 33]
    capped = settle([{"key": "a", "points": 70.0, "of": 70}, {"key": "b", "points": 50.0, "of": 50}], 100)
    assert capped[-1] == {"key": "limit", "points": -20, "of": 20}


def draft(**values) -> EntityDraft:
    base = {"entity_type": "place", "external_id": "1", "title": "Fern Cafe", "city": "Lisbon", "country": "PT"}
    return EntityDraft(**{**base, "attributes": {"category": "cafe", "opening_hours": "Mo-Su"}, **values})


def test_entity_points_add_up_and_place_is_judged_apart():
    full = draft(url="https://fern.example", contacts={"email": "hi@fern.example", "phone": "+351 1"})
    for d in (draft(), full):
        for goal in ("", "cafe", "cafes and a cafe in Lisbon", "robots"):
            verdict = by_rules(d, goal, Taste())
            assert sum(p["points"] for p in verdict.parts) == verdict.score
    parts = {p["key"]: p for p in by_rules(full, "a cafe in Lisbon", Taste()).parts}
    assert parts["match"]["words"] == ["cafe"] and parts["location"]["words"] == ["lisbon"]
    assert parts["match"]["points"] + parts["location"]["points"] == 20 and not parts["location"]["skipped"]
    assert {p["key"]: p for p in by_rules(full, "a cafe", Taste()).parts}["location"]["skipped"]
    nowhere = EntityDraft(entity_type="domain", external_id="2", title="fern.example")
    assert "location" not in {p["key"] for p in by_rules(nowhere, "fern", Taste()).parts}


def test_finds_from_before_keep_an_honest_remainder():
    row = Entity(
        ai_score=71, scored_by="rules", contacts_json={"email": "a@b.example"}, attributes_json={"a": 1}, url=""
    )
    parts = entity_parts(row)
    assert sum(p["points"] for p in parts) == 71 and {p["key"] for p in parts} == {
        "start",
        "earlier",
        "contact",
        "details",
    }
    assert entity_parts(Entity(ai_score=50, scored_by="finder", contacts_json={}, attributes_json={}, url="")) == []


def test_a_rule_can_take_points_instead_of_hiding_the_find():
    rule = AIFeedbackRule(field="attr.category", operator="equals", pattern="cafe", description="Skip cafes", hits=0,
                          meta={"effect": "penalty", "points": 30})  # fmt: skip
    before = by_rules(draft(), "", Taste())
    after = take_points(before, draft(), [rule])
    assert after.score == before.score - 30 and rule.hits == 1
    assert sum(p["points"] for p in after.parts) == after.score
    assert take_points(before, draft(attributes={"category": "bar"}), [rule]) == before


def test_creators_lose_points_to_a_soft_rule_too(ctx, workspace):
    found, uploads = channel(1, language="en"), videos(1)
    candidate = Candidate(found, uploads, compute_metrics(found, uploads), parse_contacts(found.description))
    with ctx.db.session() as s:
        for field, pattern, meta in (("country", "US", {"effect": "penalty", "points": 9}), ("country", "US", {})):
            s.add(AIFeedbackRule(workspace_id=workspace.id, kind="filter", status="active", source="manual", field=field,
                                 operator="equals", pattern=pattern, description="Less of these", meta=meta))  # fmt: skip
    committee = heuristic_committee(candidate, workspace)
    before = committee.closer.ai_score
    Pipeline(ctx, workspace, None).take_points(candidate, committee)
    assert committee.closer.ai_score == before - 9
    assert [a.model_dump() for a in committee.adjustments] == [{"rule": "Less of these", "points": -9}]
    with ctx.db.session() as s:
        assert sorted(s.scalars(select(AIFeedbackRule.hits))) == [0, 1]  # the other one hides, which is not done here


# History ---------------------------------------------------------------------------


def test_timeline_tells_everything_once_and_in_order(lead):
    client, ctx, creator_id = lead
    url = f"/api/creators/{creator_id}"
    assert client.post(f"{url}/feedback", json={"action": "reject", "reason": "WRONG_NICHE", "note": "Too loud"}).status_code == 200  # fmt: skip
    assert client.post(f"{url}/undo").status_code == 200
    assert client.post(f"{url}/feedback", json={"action": "approve"}).status_code == 200
    client.post("/api/notes", json={"creator_id": creator_id, "body": "Nice voice"})
    with ctx.db.session() as s:
        creator, now = s.get_one(Creator, creator_id), utcnow()
        creator.found_at = now - timedelta(days=9)
        s.add_all([
            BrowserSession(workspace_id=creator.workspace_id, creator_id=creator_id, status="done", steps=[{}, {}],
                           findings={"emails": ["hi@a.example"]}, start_url="https://a.example", started_at=now - timedelta(days=3)),
            OutreachMessage(workspace_id=creator.workspace_id, creator_id=creator_id, subject="Hello", body="Hi",
                            status="simulated", dry_run=True, sent_at=now - timedelta(days=2), created_at=now - timedelta(days=2, hours=1)),
        ])  # fmt: skip
    page = client.get(f"{url}/timeline").json()
    events = page["items"]
    assert [e["type"] for e in events][-5:] == ["simulated", "drafted", "browser", "scored", "found"]
    assert {e["type"] for e in events[:-5]} == {"note", "approve", "undone", "reject"}
    assert events == sorted(events, key=lambda e: e["at"], reverse=True) and not page["has_more"]
    by = {e["type"]: e for e in events}
    assert (
        by["reject"]["values"] == {"reason": "WRONG_NICHE", "taken_back": True} and by["reject"]["detail"] == "Too loud"
    )
    assert by["reject"]["actor"] == "owner" and by["browser"]["detail"] == "hi@a.example"
    assert [e["id"] for e in client.get(f"{url}/timeline?oldest=true").json()["items"]] == [e["id"] for e in events][
        ::-1
    ]
    assert {e["kind"] for e in client.get(f"{url}/timeline?kind=outreach").json()["items"]} == {"outreach"}
    seen, cursor = [], ""
    while cursor is not None:
        part = client.get(f"{url}/timeline?limit=4&cursor={cursor}").json()
        seen, cursor = seen + [e["id"] for e in part["items"]], part["next_cursor"]
    assert seen == [e["id"] for e in events]
    assert client.get("/api/creators/999/timeline").status_code == 404


def test_every_demo_timeline_loads(demo):
    for path, query in (("creators", "status=approved"), ("entities", "type=place&status=approved")):
        for item in demo.get(f"/api/{path}?{query}&limit=40").json()["items"]:
            events = demo.get(f"/api/{path}/{item['id']}/timeline").json()["items"]
            assert {"found", "scored"} <= {e["type"] for e in events}


# The funnel and filters -------------------------------------------------------------


@pytest.mark.parametrize(("kind", "path"), [("creator", "creators"), ("place", "entities")])
def test_each_stage_of_the_funnel_opens_a_list_of_the_same_length(demo, kind, path):
    numbers = demo.get(f"/api/dashboard?entity_type={kind}").json()["pipeline"]
    tab = {"found": "all", "screened": "screened", "needs_review": "pending", "approved": "approved"}
    kinds = "" if kind == "creator" else f"type={kind}&"
    for stage, status in tab.items():
        assert demo.get(f"/api/{path}?{kinds}status={status}&limit=1").json()["total"] == numbers[stage], stage
    assert numbers["found"] >= numbers["screened"] >= numbers["approved"] >= numbers["contacted"] >= numbers["replied"]
    if kind == "creator":
        board = demo.get("/api/outreach").json()["items"]
        assert sum(i["contacted"] for i in board) == numbers["contacted"] > 0
        assert sum(i["replied"] for i in board) == numbers["replied"] > 0


def test_filters_narrow_creators(demo):
    every = demo.get("/api/creators?status=all&limit=100").json()["items"]
    get = lambda q: demo.get(f"/api/creators?status=all&limit=100&{q}").json()  # noqa: E731
    found = get("min_score=75")
    assert found["total"] and all(c["ai_score"] >= 75 for c in found["items"])
    assert all(c["email"] for c in get("contact=email")["items"])
    missing = get("contact=missing")["items"]
    assert missing and not any(c["email"] or c["discord"] for c in missing)
    assert {c["integrity_badge"] for c in get("integrity=suspected&integrity=verified")["items"]} == {
        "suspected",
        "verified",
    }
    assert get("platform=twitch")["total"] == 0 and get("platform=youtube")["total"] >= len(every)
    facets = demo.get("/api/creators/facets?status=approved").json()
    assert "platform" not in facets  # one platform is nothing to choose from
    assert (
        sum(f["count"] for f in facets["integrity"])
        == demo.get("/api/creators?status=approved&limit=1").json()["total"]
    )
    assert demo.get("/api/creators?contact=pigeon").status_code == 422


def test_filters_narrow_places_and_pins(demo):
    get = lambda q: demo.get(f"/api/entities?type=place&status=all&limit=200&{q}").json()  # noqa: E731
    one = get("")["items"][0]
    where = (one["city"], one["attributes"]["category"])
    same = get(f"city={where[0]}&attr=category={where[1]}")["items"]
    assert one["id"] in [i["id"] for i in same] and {(i["city"], i["attributes"]["category"]) for i in same} == {where}
    assert get(f"attr=category={where[1]}&attr=category=other")["total"] == 0
    assert all(
        not i["contacts"].get("email") and not i["contacts"].get("phone") for i in get("contact=missing")["items"]
    )
    assert demo.get("/api/entities?type=place&attr=no'pe=x").status_code == 422
    pins = demo.get("/api/entities/map?min_score=80").json()["items"]
    assert pins and all(p["score"] >= 80 for p in pins)


def test_tags_and_notes_filter_and_decorate(lead):
    client, ctx, creator_id = lead
    with ctx.db.session() as s:
        add_creator(s, s.scalars(select(Workspace.id)).one(), 2, status="pending")
    assert client.post("/api/tags", json={"name": "Top Pick!", "tone": "positive"}).json()["tag"]["slug"] == "top-pick"
    assert client.post("/api/tags", json={"name": "top pick"}).status_code == 409
    assert client.post("/api/tags", json={"name": "!!"}).status_code == 422
    both = {"creator_id": creator_id, "slug": "top-pick"}
    assert client.post("/api/tags/put", json=both).status_code == 204
    assert client.post("/api/tags/put", json=both).status_code == 204  # the same again changes nothing
    assert client.post("/api/tags/put", json={**both, "slug": "gone"}).status_code == 404
    assert client.post("/api/tags/put", json={**both, "entity_id": 1}).status_code == 422
    note = client.post("/api/notes", json={"creator_id": creator_id, "body": "Call first", "pinned": True}).json()[
        "note"
    ]
    titles = lambda q: [c["id"] for c in client.get(f"/api/creators?{q}").json()["items"]]  # noqa: E731
    assert titles("tag=top-pick") == titles("notes=any") == titles("notes=pinned") == [creator_id]
    assert len(titles("tag=none")) == 1 and len(titles("tag=none&tag=top-pick")) == 2
    row = client.get(f"/api/creators/{creator_id}").json()
    assert row["tags"] == [{"slug": "top-pick", "name": "Top Pick!", "tone": "positive"}]
    assert (row["notes"], row["pinned_note"]) == (1, "Call first")
    assert client.get("/api/tags").json()["tags"][0]["count"] == 1
    assert [e["type"] for e in client.get(f"/api/creators/{creator_id}/timeline").json()["items"]].count("tagged") == 1
    assert client.post("/api/tags/drop", json=both).status_code == 204 and titles("tag=top-pick") == []
    assert client.delete(f"/api/notes/{note['id']}").json()["deleted"]["body"] == "Call first"
    assert titles("notes=any") == []


def test_snoozed_leads_leave_the_queue_and_come_back(lead):
    client, ctx, creator_id = lead
    with ctx.db.session() as s:
        s.get_one(Creator, creator_id).snoozed_until = utcnow() + timedelta(days=1)
    data = client.get("/api/creators").json()
    assert data["items"] == [] and data["counts"] == {"pending": 0, "snoozed": 1}
    assert client.get("/api/badges").json()["pending"] == 0
    assert client.get("/api/creators?snoozed=true").json()["total"] == 1
    assert client.get("/api/dashboard").json()["pipeline"]["found"] == 1  # still counted
    with ctx.db.session() as s:
        s.get_one(Creator, creator_id).snoozed_until = utcnow() - timedelta(minutes=1)
    assert client.get("/api/creators").json()["counts"] == {"pending": 1}


# Notes ------------------------------------------------------------------------------


def test_two_people_cannot_overwrite_each_others_note(lead):
    client, _, creator_id = lead
    note = client.post("/api/notes", json={"creator_id": creator_id, "body": "One"}).json()["note"]
    url = f"/api/notes/{note['id']}"
    second = client.patch(url, json={"body": "Two", "expected_version": 1}).json()["note"]
    assert (second["version"], second["author_name"]) == (2, "owner")
    assert client.patch(url, json={"body": "Three", "expected_version": 1}).status_code == 409
    assert client.patch(url, json={"pinned": True, "expected_version": 2}).json()["note"]["version"] == 2
    assert client.get(f"/api/notes?creator_id={creator_id}").json()["notes"][0]["body"] == "Two"
    assert client.get("/api/notes").status_code == 422 and client.get("/api/notes?creator_id=999").status_code == 404
    assert client.post("/api/notes", json={"creator_id": creator_id, "body": "x" * 20_001}).status_code == 422


def test_looking_is_all_a_viewer_may_do(lead):
    client, _, creator_id = lead
    note = client.post("/api/notes", json={"creator_id": creator_id, "body": "One"}).json()["note"]["id"]
    client.post("/api/tags", json={"name": "Later"})
    rule = {"kind": "filter", "field": "text", "operator": "contains", "pattern": "x y"}
    rule_id = client.post("/api/learning/rules", json=rule).json()["id"]
    viewer(client)
    assert client.get(f"/api/notes?creator_id={creator_id}").status_code == 200
    assert client.get(f"/api/creators/{creator_id}/timeline").status_code == 200
    tag = {"creator_id": creator_id, "slug": "later"}
    for method, url, body in (
        ("POST", "/api/notes", {"creator_id": creator_id, "body": "x"}),
        ("PATCH", f"/api/notes/{note}", {"body": "x"}),
        ("DELETE", f"/api/notes/{note}", None),
        ("POST", "/api/tags", {"name": "More"}),
        ("POST", "/api/tags/put", tag),
        ("POST", "/api/tags/drop", tag),
        ("DELETE", "/api/tags/1", None),
        ("POST", f"/api/learning/rules/{rule_id}/restore", None),
    ):
        assert client.request(method, url, json=body).status_code == 403, url
    client.post("/api/auth/logout")
    assert client.post("/api/auth/login", json={"username": "owner", "password": PASSWORD}).status_code == 200


def test_search_index_follows_every_change(lead):
    client, ctx, creator_id = lead
    find = "SELECT count(*) FROM lead_notes_fts WHERE lead_notes_fts MATCH :q"
    note = client.post("/api/notes", json={"creator_id": creator_id, "body": "Loves cafés"}).json()["note"]["id"]

    def hits(word: str) -> int:
        with ctx.db.session() as s:
            return s.scalar(text(find), {"q": word})

    assert hits("cafe") == 1 and hits("tea") == 0
    client.patch(f"/api/notes/{note}", json={"body": "Loves tea"})
    assert hits("cafe") == 0 and hits("tea") == 1
    with ctx.db.session() as s:
        s.delete(s.get_one(Creator, creator_id))  # takes its notes along
    assert hits("tea") == 0
    with ctx.db.engine.begin() as connection:
        assert search_index.ready(connection) and search_index.healthy(connection)
        connection.execute(text("INSERT INTO lead_notes_fts(lead_notes_fts) VALUES ('delete-all')"))
        assert search_index.rebuild(connection) == [*search_index.tables()] and search_index.healthy(connection)


def test_a_note_belongs_to_exactly_one_lead(ctx, workspace):
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError), ctx.db.session() as s:
        s.add(LeadNote(workspace_id=workspace.id, body="Lost"))


# Rules and link checks --------------------------------------------------------------


def test_rules_show_what_taught_them_and_come_back(demo):
    rules = demo.get("/api/learning").json()["filters"]
    assert len(rules) >= 3
    for rule in rules:
        evidence = demo.get(f"/api/learning/rules/{rule['id']}/evidence").json()
        assert len(evidence) == rule["evidence_count"] > 0
        assert all(e["ref"].startswith("creator:") and e["title"] for e in evidence)
    gone = max(rules, key=lambda r: r["hits"])
    url = f"/api/learning/rules/{gone['id']}"
    assert demo.post(f"{url}/restore").status_code == 404  # nothing was deleted
    assert demo.delete(url).status_code == 204
    assert demo.post(f"{url}/restore").json() == gone
    assert demo.post(f"{url}/restore").status_code == 404


def test_rules_can_be_rewritten(admin):
    body = {"kind": "filter", "field": "text", "operator": "contains", "pattern": "giveaway"}
    url = f"/api/learning/rules/{admin.post('/api/learning/rules', json=body).json()['id']}"
    edit = {"field": "subscribers", "operator": "lt", "pattern": "5000", "effect": "penalty", "points": 20}
    rule = admin.patch(url, json=edit).json()
    assert (rule["field"], rule["operator"], rule["pattern"]) == ("subscribers", "lt", "5000")
    assert rule["meta"] == {"effect": "penalty", "points": 20} and "giveaway" not in rule["description"]
    assert admin.patch(url, json={"effect": "skip"}).json()["meta"] == {}
    assert admin.patch(url, json={"field": "language"}).status_code == 422  # "is below" makes no sense there
    assert admin.patch(url, json={"points": 99, "effect": "penalty"}).status_code == 422
    assert admin.get("/api/learning").json()["filters"][0]["field"] == "subscribers"


def test_win_rates_end_at_the_shown_number(demo):
    for query in demo.get("/api/learning").json()["queries"]:
        if query["precision"] is not None:
            assert abs(query["trend"][-1] - query["precision"]) < 1, query


def test_the_link_can_be_checked_after_all_planned_checks(demo):
    ctx = demo.app.state.ctx
    with ctx.db.session() as s:
        promo = s.scalars(select(PromoCampaign).where(PromoCampaign.video_id != "")).first()
        promo_id = promo.id
        for shot in promo.snapshots:
            shot.taken_at, shot.status, shot.link_present = shot.due_at, "ok", True
    first = demo.post(f"/api/promos/{promo_id}/check").json()["snapshots"]
    assert {x["label"] for x in first} == {"T+1h", "T+24h", "T+7d", "T+30d", "Now"}
    again = demo.post(f"/api/promos/{promo_id}/check").json()["snapshots"]
    looked = [next(x["taken_at"] for x in shots if x["label"] == "Now") for shots in (first, again)]
    assert len(again) == 5 and looked[1] > looked[0]
    with ctx.db.session() as s:
        booked = s.scalars(select(PromoCampaign).where(PromoCampaign.video_id == "")).first()
        assert not s.scalar(select(PromoSnapshot.id).where(PromoSnapshot.promo_id == booked.id))
        waiting = booked.id
    assert demo.post(f"/api/promos/{waiting}/check").status_code == 409  # no video yet


def test_a_database_from_a_computer_without_full_text_search_is_repaired(ctx, monkeypatch):
    gone = "SELECT count(*) FROM sqlite_master WHERE type = 'trigger'"
    monkeypatch.setattr(search_index, "supported", lambda _: False)
    with ctx.db.engine.begin() as connection:
        assert search_index.ensure(connection) is False
        assert connection.scalar(text(gone)) == 0  # every change of a lead would fail with them
    monkeypatch.undo()
    with ctx.db.engine.begin() as connection:
        assert search_index.ensure(connection) is True
        assert connection.scalar(text(gone)) == len(search_index.triggers()) and search_index.healthy(connection)


@pytest.mark.parametrize(("path", "sort"), [("creators?status=all", "score"), ("creators?status=all", "newest"), ("entities?type=place&status=all", "score"), ("entities?type=place&status=all", "title")])  # fmt: skip
def test_every_order_can_be_turned_around(demo, path, sort):
    key = {"score": "ai_score", "newest": "found_at", "title": "title"}[sort]
    down, up = (
        [i[key] for i in demo.get(f"/api/{path}&sort={sort}&limit=100&reverse={r}").json()["items"]] for r in ("0", "1")
    )
    lower = [str(v).lower() if sort == "title" else v for v in down]
    assert lower == sorted(lower, reverse=sort != "title") and up[0] != down[0]
