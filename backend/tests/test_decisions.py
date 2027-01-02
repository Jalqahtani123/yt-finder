"""Many leads at once, and undo that leaves nothing behind."""

from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient
from helpers import add_creator
from sqlalchemy import select, text
from test_leads import viewer

from scoutos.db.models import (
    AIFeedbackRule,
    AuditLog,
    Creator,
    Entity,
    EntityFeedback,
    FeedbackEvent,
    FraudEntry,
    Query,
    Workspace,
)


@pytest.fixture
def many(admin: TestClient):
    """Six creators to review, all found by one search."""
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        workspace = s.scalars(select(Workspace)).one()
        query = s.scalars(select(Query)).first()
        ids = [add_creator(s, workspace.id, n, status="pending", query_id=query.id).id for n in range(1, 7)]
    return admin, ctx, ids


def act(client: TestClient, ids: list[int], action: str, kind: str = "creators", **more):
    return client.post(f"/api/{kind}/bulk-action", json={"ids": ids, "action": action, **more})


def statuses(ctx, ids: list[int]) -> list[str]:
    with ctx.db.session() as s:
        return [s.get_one(Creator, i).status for i in ids]


def test_one_that_cannot_change_does_not_stop_the_others(many):
    client, ctx, ids = many
    with ctx.db.session() as s:
        talking = s.get_one(Creator, ids[2])
        talking.status, talking.stage = "approved", "contacted"
    answer = act(client, [*ids, 999, ids[0]], "reject", reason_code="WRONG_NICHE", note="Same niche").json()
    assert answer["succeeded"] == [i for i in ids if i != ids[2]]  # each once, in the order they came
    assert [(x["id"], x["reason"]) for x in answer["skipped"]] == [
        (ids[2], "This creator is already in outreach. Move them to Declined instead."),
        (999, "Not found any more"),
    ]
    assert statuses(ctx, ids).count("rejected") == 5 and statuses(ctx, ids)[2] == "approved"
    with ctx.db.session() as s:
        rows = s.scalars(select(AuditLog).where(AuditLog.action == "lead.bulk")).all()
        assert len(rows) == 1 and rows[0].detail["ids"] == answer["succeeded"] and rows[0].detail["skipped"] == 2
        assert s.scalars(select(FeedbackEvent)).first().note == "Same niche"
    lines = [a["message"] for a in client.get("/api/dashboard").json()["activity"]]
    assert "Rejected 5 creators at once" in lines and not [
        line for line in lines if line.startswith("Rejected QuietPixel")
    ]


@pytest.mark.parametrize("action", ["approve", "skip", "reject", "ban"])
def test_a_ban_survives_a_decision_about_many(many, action):
    client, ctx, ids = many
    act(client, ids[:1], "ban", reason="LOW_QUALITY_OR_DEAD")
    answer = act(client, ids, action, reason="WRONG_NICHE" if action in ("reject", "ban") else None).json()
    assert answer["succeeded"] == ids[1:]
    assert [(x["id"], x["reason"]) for x in answer["skipped"]] == [(ids[0], "Already banned")]
    client.post("/api/bulk-undo", json={"token": answer["undo_token"]})
    assert statuses(ctx, ids) == ["banned", *["pending"] * 5]


def test_a_decision_that_stands_is_not_made_twice(many):
    client, ctx, ids = many
    act(client, ids[:2], "approve")
    answer = act(client, ids[:3], "approve").json()
    assert answer["succeeded"] == [ids[2]] and {x["reason"] for x in answer["skipped"]} == {"Already approved"}
    with ctx.db.session() as s:
        assert len(s.scalars(select(FeedbackEvent)).all()) == 3
    assert act(client, ids[:1], "strong_approve").json()["succeeded"] == ids[:1]  # says more than before


def test_a_batch_teaches_as_much_as_one_by_one(many):
    client, ctx, ids = many
    with ctx.db.session() as s:
        for i in ids:
            s.get_one(Creator, i).spoken_language = "pl"
    act(client, ids, "reject", reason="WRONG_LANGUAGE")
    suggested = [r for r in client.get("/api/learning").json()["filters"] if r["status"] == "suggested"]
    assert [(r["field"], r["pattern"]) for r in suggested] == [("language", "pl")]


def test_undoing_a_batch_leaves_nothing_behind(many):
    client, ctx, ids = many
    with ctx.db.session() as s:
        before = [(q.approved, q.rejected) for q in s.scalars(select(Query).order_by(Query.id))]
    token = act(client, ids, "ban", reason="LOW_QUALITY_OR_DEAD").json()["undo_token"]
    assert set(statuses(ctx, ids)) == {"banned"}
    answer = client.post("/api/bulk-undo", json={"token": token}).json()
    assert len(answer["succeeded"]) == 6 and answer["skipped"] == [] and set(statuses(ctx, ids)) == {"pending"}
    with ctx.db.session() as s:
        assert not s.scalar(select(AIFeedbackRule.id).where(AIFeedbackRule.kind == "penalty"))
        assert not s.scalar(select(FraudEntry.id))
        assert [(q.approved, q.rejected) for q in s.scalars(select(Query).order_by(Query.id))] == before
    assert client.post("/api/bulk-undo", json={"token": token}).status_code == 404  # once is enough


def test_undoing_a_batch_respects_newer_decisions(many):
    client, ctx, ids = many
    token = act(client, ids[:3], "skip").json()["undo_token"]
    client.post(f"/api/creators/{ids[1]}/feedback", json={"action": "approve"})
    answer = client.post("/api/bulk-undo", json={"token": token}).json()
    assert sorted(answer["succeeded"]) == [ids[0], ids[2]]
    assert [x["reason"] for x in answer["skipped"]] == ["There is a newer decision on this one"]
    assert statuses(ctx, ids[:3]) == ["pending", "approved", "pending"]


def test_tags_on_many_undo_only_what_changed(many):
    client, ctx, ids = many
    client.post("/api/tags", json={"name": "Later"})
    client.post("/api/tags/put", json={"creator_id": ids[0], "slug": "later"})
    token = act(client, ids[:3], "tag", tag="later").json()["undo_token"]
    tagged = lambda: client.get("/api/creators?tag=later").json()["total"]  # noqa: E731
    assert tagged() == 3
    events = client.get(f"/api/creators/{ids[1]}/timeline").json()["items"]
    assert [e["values"]["tag"] for e in events if e["type"] == "tagged"] == ["Later"]
    client.post("/api/bulk-undo", json={"token": token})
    assert tagged() == 1  # the one that had it before keeps it
    assert act(client, ids, "tag", tag="nope").status_code == 404
    assert act(client, [ids[0]], "untag", tag="later").json()["succeeded"] == [ids[0]] and tagged() == 0


def test_limits_reasons_and_roles(many):
    client, _, ids = many
    assert act(client, list(range(1, 202)), "skip").status_code == 422
    assert act(client, [], "skip").status_code == 422
    assert act(client, ids, "delete").status_code == 422
    assert act(client, ids, "reject", reason="WRONG_CATEGORY").status_code == 422  # that one is for places
    missing = act(client, ids, "reject").json()
    assert missing["succeeded"] == [] and missing["undo_token"] == "" and len(missing["skipped"]) == 6
    event = client.post(f"/api/creators/{ids[0]}/feedback", json={"action": "skip"}).json()["event_id"]
    viewer(client)
    assert act(client, ids, "approve").status_code == 403 and act(client, ids, "approve", "entities").status_code == 403
    assert client.post("/api/bulk-undo", json={"token": "x"}).status_code == 403
    assert client.post(f"/api/feedback/{event}/undo").status_code == 403


def test_places_work_the_same(demo):
    ctx = demo.app.state.ctx
    ids = [e["id"] for e in demo.get("/api/entities?type=place&limit=5").json()["items"]]
    answer = act(demo, ids, "reject", "entities", reason="DUPLICATE").json()
    assert answer["succeeded"] == ids
    demo.post("/api/bulk-undo", json={"token": answer["undo_token"]})
    with ctx.db.session() as s:
        assert {s.get_one(Entity, i).status for i in ids} == {"pending"}
        mine = select(AIFeedbackRule.id).where(AIFeedbackRule.entity_id.in_(ids), AIFeedbackRule.kind == "penalty")
        assert not s.scalar(mine)


def test_the_lock_is_taken_at_once_and_held_briefly(many):
    """Another writer waits a moment instead of failing, and the whole batch is one transaction."""
    client, ctx, ids = many
    waited: list[float] = []

    def write() -> None:
        for _ in range(20):
            began = time.monotonic()
            with ctx.db.session() as s:
                s.execute(text("UPDATE workspaces SET name = name"))
            waited.append(time.monotonic() - began)

    other = threading.Thread(target=write)
    other.start()
    for action in ("skip", "approve", "skip", "approve"):
        assert len(act(client, ids, action).json()["succeeded"]) == 6
    other.join()
    assert len(waited) == 20 and max(waited) < 2


# Exact undo ------------------------------------------------------------------------


@pytest.mark.parametrize("before", ["skipped", "rejected", "approved", "filtered"])
def test_undo_returns_to_what_it_was_before(many, before):
    client, ctx, ids = many
    url = f"/api/creators/{ids[0]}"
    first = {"skipped": {"action": "skip"}, "rejected": {"action": "reject", "reason": "WRONG_NICHE", "note": "No"}, "approved": {"action": "approve"}}  # fmt: skip
    if before in first:
        client.post(f"{url}/feedback", json=first[before])
    else:
        with ctx.db.session() as s:
            s.get_one(Creator, ids[0]).status = "filtered"
    with ctx.db.session() as s:
        query = s.get_one(Creator, ids[0]).query
        counted, rules = (query.approved, query.rejected), s.query(AIFeedbackRule).filter_by(kind="penalty").count()
    second = {"action": "reject", "reason": "BAD_PROMO_FIT"} if before == "approved" else {"action": "approve"}
    event = client.post(f"{url}/feedback", json=second).json()["event_id"]
    assert client.post(f"/api/feedback/{event}/undo").json() == {"creator_id": ids[0], "status": before}
    with ctx.db.session() as s:
        creator = s.get_one(Creator, ids[0])
        assert creator.status == before and creator.stage == ("approved" if before == "approved" else "")
        assert (creator.query.approved, creator.query.rejected) == counted
        assert s.query(AIFeedbackRule).filter_by(kind="penalty").count() == rules
        standing = s.scalars(select(FeedbackEvent.action).where(FeedbackEvent.undone.is_(False))).all()
        assert standing == ([first[before]["action"]] if before in first else [])
    assert client.post(f"/api/feedback/{event}/undo").status_code == 409  # not twice


def test_undo_by_event_for_places_and_strangers(demo):
    ctx = demo.app.state.ctx
    place = demo.get("/api/entities?type=place").json()["items"][0]["id"]
    event = demo.post(f"/api/entities/{place}/feedback", json={"action": "ban", "reason": "LOW_QUALITY"}).json()[
        "event_id"
    ]
    answer = demo.post(f"/api/feedback/{event}/undo?kind=entity").json()
    assert answer == {"entity_id": place, "status": "pending"}
    with ctx.db.session() as s:
        assert s.get_one(EntityFeedback, event).undone and not s.scalar(
            select(FraudEntry.id).where(FraudEntry.entity_id == place)
        )
        elsewhere = Workspace(name="Other")
        s.add(elsewhere)
        s.flush()
        hidden = FeedbackEvent(workspace_id=elsewhere.id, creator_id=add_creator(s, elsewhere.id, 9).id, action="skip")
        s.add(hidden)
        s.flush()
        other = hidden.id
    assert demo.post(f"/api/feedback/{other}/undo").status_code == 404
    assert demo.post("/api/feedback/999999/undo").status_code == 404
