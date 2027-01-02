"""Finding the same lead twice, and making one of two without losing a row."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from helpers import add_creator
from sqlalchemy import func, select, text
from test_leads import viewer

from scoutos.core.clock import utcnow
from scoutos.db.models import (
    ActivityLog,
    AIFeedbackRule,
    AuditLog,
    Base,
    BrowserSession,
    Creator,
    CreatorLink,
    DuplicateDismissal,
    Entity,
    EntityTag,
    FeedbackEvent,
    FraudEntry,
    LeadNote,
    OutreachMessage,
    PromoCampaign,
    Query,
    Tag,
    User,
    Workspace,
)
from scoutos.leads import duplicates, tags
from scoutos.leads.duplicates import find, metres, url_key


def place(s, workspace_id: int, number: int, **values) -> Entity:
    row = Entity(**{"workspace_id": workspace_id, "entity_type": "place", "external_id": f"row-{number}",
                    "title": f"Cafe {number}", "source_plugin": "csv-import", "status": "pending", **values})  # fmt: skip
    s.add(row)
    s.flush()
    return row


@pytest.fixture
def two(admin: TestClient):
    """The same person on two platforms, with something of everything on both sides."""
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        ws, user = s.scalars(select(Workspace)).one().id, s.scalars(select(User)).one().id
        query = s.scalars(select(Query)).first()
        a = add_creator(s, ws, 1, title="Café Pixel", email="hi@pixel.example", status="approved", stage="contacted", query_id=query.id, links=["https://pixel.example"], emails=["hi@pixel.example"])  # fmt: skip
        b = add_creator(s, ws, 2, title="Cafe Pixel Live", email="HI@pixel.example ", platform="twitch", platform_id="991", handle="@cafepixel", url="https://twitch.tv/cafepixel", discord="discord.gg/pixel", emails=["live@pixel.example"], links=["https://pixel.example", "https://shop.example"], subscribers=44_000)  # fmt: skip
        other = add_creator(s, ws, 3, title="Someone else", email="else@other.example")
        for lead, text_ in ((a, "Prefers Tuesdays"), (b, "Streams at night")):
            s.add(LeadNote(workspace_id=ws, creator_id=lead.id, body=text_))
        for slug, leads in (("spring", (a, b)), ("night", (b,))):
            tag = Tag(workspace_id=ws, name=slug.title(), slug=slug)
            s.add(tag)
            s.flush()
            for lead in leads:
                tags.put(s, tag, "creator_id", lead.id)
        s.add_all(
            [
                OutreachMessage(
                    workspace_id=ws,
                    creator_id=a.id,
                    subject="Hello",
                    status="sent",
                    to_email=a.email,
                    sent_at=utcnow(),
                ),
                OutreachMessage(workspace_id=ws, creator_id=b.id, subject="Hi again", status="queued", to_email=b.email),
                OutreachMessage(
                    workspace_id=ws, creator_id=b.id, direction="in", status="received", body="How much do you pay?"
                ),
                PromoCampaign(workspace_id=ws, creator_id=b.id, tracking_code="PIXEL", share_token="t" * 20),
                BrowserSession(workspace_id=ws, creator_id=b.id, start_url="https://twitch.tv/cafepixel"),
                FraudEntry(workspace_id=ws, kind="handle", value="cafepixel", creator_id=b.id),
                CreatorLink(workspace_id=ws, source_id=a.id, target_id=b.id, target_ref="991", kind="same_person"),
                CreatorLink(workspace_id=ws, source_id=b.id, target_id=other.id, target_ref="UC3", kind="featured"),
                CreatorLink(workspace_id=ws, source_id=other.id, target_id=b.id, target_ref="991", kind="featured"),
                ActivityLog(workspace_id=ws, kind="approved", message="Found", data={"creator_id": b.id}),
                DuplicateDismissal(workspace_id=ws, kind="creator", first_id=b.id, second_id=other.id),
                FeedbackEvent(workspace_id=ws, creator_id=a.id, action="approve", score=1, query_id=query.id, user_id=user, before="pending"),
            ]
        )  # fmt: skip
        return admin, ctx, a.id, b.id, other.id


def nothing_points_nowhere(ctx) -> None:
    """Every reference in the whole database leads to a row, also those SQLite does not enforce."""
    with ctx.db.session() as s:
        assert s.execute(text("PRAGMA foreign_key_check")).all() == []
        assert s.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        for table in Base.metadata.tables.values():
            for key in table.foreign_keys:
                missing = select(func.count()).where(key.parent.is_not(None), key.parent.not_in(select(key.column)))
                assert s.scalar(missing) == 0, f"{key.parent} points nowhere"


def resolve(client: TestClient, action: str, kind: str, first: int, second: int, **more):
    body = {"action": action, "kind": kind, "first_id": first, "second_id": second, **more}
    return client.post("/api/duplicates/resolve", json=body)


# Finding them ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("https://www.Own.example/", "http://own.example"),
        ("own.example/shop/?utm_source=x&fbclid=1", "https://m.own.example/shop"),
        ("https://youtube.com/@QuietPixel", "https://www.youtube.com/@quietpixel/?si=abc"),
        ("https://own.example/a?b=2&a=1", "https://own.example/a?a=1&b=2"),
    ],
)
def test_the_same_link_written_in_another_way(one, other):
    assert url_key(one) == url_key(other) != ""


@pytest.mark.parametrize("url", ["", "  ", "https://linktr.ee", "https://www.linktr.ee/", "https://youtube.com", "not a link", "http://[broken", "https://localhost/x"])  # fmt: skip
def test_links_that_lead_to_nobody(url):
    assert url_key(url) == ""


def test_links_that_only_look_alike():
    assert url_key("https://linktr.ee/one") != url_key("https://linktr.ee/two")
    assert url_key("https://youtube.com/channel/UCabc") != url_key("https://youtube.com/channel/UCABC")


def test_creators_match_by_address_link_person_and_handle(ctx, workspace):
    with ctx.db.session() as s:
        ws = workspace.id
        alike = [
            ("email", {"email": "a@x.example"}, {"email": " A@X.example"}),
            ("url", {"url": "https://x.example/me"}, {"url": "http://www.x.example/me/"}),
            ("person", {"person_key": "k1"}, {"person_key": "k1"}),
            ("handle", {"handle": "@Same"}, {"handle": "same"}),
        ]
        expected, number = {}, 0
        for reason, first, second in alike:
            ids = []
            for values in (first, second):
                number += 1
                blank = {"email": "", "url": "", "handle": f"h{number}"}
                ids.append(add_creator(s, ws, number, **(blank | values)).id)
            expected[tuple(ids)] = reason
        add_creator(s, ws, 90, email="", url="", handle="", person_key="")
        add_creator(s, ws, 91, email="", url="", handle="", person_key="")
        add_creator(
            s, ws, 92, handle="same", platform="twitch", email="", url=""
        )  # the same name elsewhere says little
        stranger = Workspace(name="Other")
        s.add(stranger)
        s.flush()
        add_creator(s, stranger.id, 93, email="a@x.example")
        found = find(s, ws, "creator")
        assert {(p.first, p.second): p.reasons[0] for p in found} == expected
        assert [p.level for p in found] == ["exact"] * 3 + ["strong"]  # the surest first


def test_places_match_by_name_only_where_they_are(ctx, workspace):
    def at(metres_north: float) -> dict:
        return {"lat": 38.7 + metres_north / 111_195, "lng": -9.1, "city": "Lisbon"}

    assert metres((38.7, -9.1), (38.7 + 149 / 111_195, -9.1)) == pytest.approx(149, abs=1)
    with ctx.db.session() as s:
        ws = workspace.id
        first = place(s, ws, 1, title="Fern & Co.", **at(0))
        near = place(s, ws, 2, title="FERN & CO", **at(149))
        place(s, ws, 3, title="Fern & Co.", **at(1400))  # another branch
        listed = place(s, ws, 4, title="Férn Co", city="lisbon")  # from a list without coordinates
        place(s, ws, 5, title="Fern & Co.", city="Porto")
        pairs = {(p.first, p.second): p for p in find(s, ws, "entity")}
        assert (first.id, near.id) in pairs and pairs[first.id, near.id].level == "strong"
        assert (first.id, listed.id) in pairs
        assert len([1 for p in pairs if listed.id not in p]) == 1


def test_branches_of_a_chain_are_not_the_same_place(ctx, workspace):
    with ctx.db.session() as s:
        ws = workspace.id
        shared = {"url": "https://chain.example", "contacts_json": {"email": "info@chain.example"}}
        a = place(s, ws, 1, title="Chain Centre", lat=38.7, lng=-9.1, **shared)
        place(s, ws, 2, title="Chain Airport", lat=38.77, lng=-9.13, **shared)
        b = place(s, ws, 3, title="Chain, Centre", lat=38.7003, lng=-9.1, source_plugin="map-places-scout", **shared)
        assert [(p.first, p.second, p.level) for p in find(s, ws, "entity")] == [(a.id, b.id, "exact")]
        same_id = [
            place(s, ws, 10 + i, title=f"T{i}", external_id="node/123456", source_plugin=f"p{i}") for i in (1, 2)
        ]
        place(s, ws, 20, external_id="1234567", source_plugin="p1")  # only a row number
        place(s, ws, 21, external_id="1234567", source_plugin="p2")
        found = find(s, ws, "entity", lead=same_id[0].id)
        assert [p.reasons for p in found] == [["external_id"]]
        assert len(find(s, ws, "entity")) == 2


def test_an_agency_does_not_flood_the_list(ctx, workspace):
    with ctx.db.session() as s:
        ids = [add_creator(s, workspace.id, n, email="talent@agency.example", url="", handle=f"h{n}").id for n in range(1, 31)]  # fmt: skip
        found = find(s, workspace.id, "creator")
        assert len(found) == 29 and {p.first for p in found} == {ids[0]}


def test_only_pairs_that_need_a_decision_are_listed(two):
    client, ctx, a, b, other = two
    answer = client.get("/api/duplicates").json()
    assert answer["total"] == 1
    pair = answer["pairs"][0]
    assert (pair["kind"], pair["level"], pair["reasons"]) == ("creator", "exact", ["email"])
    assert pair["first"]["id"] == a and pair["first"]["messages"] == 1 and pair["second"]["messages"] == 2
    assert pair["second"] | {"promos": 1, "notes": 1, "platform": "twitch"} == pair["second"]
    with ctx.db.session() as s:
        s.get_one(Creator, b).status = "rejected"
    assert client.get("/api/duplicates").json() == {"pairs": [], "total": 0}
    assert client.get(f"/api/duplicates?creator_id={b}").json()["total"] == 1  # the lead itself still says so
    assert client.get(f"/api/duplicates?creator_id={other}").json()["total"] == 0
    assert client.get("/api/duplicates?creator_id=999").status_code == 404


# Deciding --------------------------------------------------------------------------------


def test_keeping_both_is_remembered_until_it_is_reopened(two):
    client, ctx, a, b, _ = two
    for first, second in ((b, a), (a, b)):  # in any order, and twice
        assert resolve(client, "keep_both", "creator", first, second).json() == {"ok": True}
    with ctx.db.session() as s:
        rows = s.scalars(select(DuplicateDismissal).filter_by(first_id=a, second_id=b)).all()
        assert len(rows) == 1
    assert client.get(f"/api/duplicates?creator_id={a}").json()["pairs"] == []
    resolve(client, "reopen", "creator", a, b)
    assert client.get(f"/api/duplicates?creator_id={a}").json()["total"] == 1


def test_the_newer_one_can_be_skipped_and_brought_back(two):
    client, ctx, a, b, _ = two
    answer = resolve(client, "skip_new", "creator", a, b).json()
    with ctx.db.session() as s:
        assert (s.get_one(Creator, a).status, s.get_one(Creator, b).status) == ("approved", "skipped")
    assert client.post(f"/api/feedback/{answer['event_id']}/undo").json() == {"creator_id": b, "status": "pending"}
    client.post(f"/api/creators/{b}/feedback", json={"action": "approve"})
    assert resolve(client, "skip_new", "creator", a, b).status_code == 409


def test_a_viewer_sees_duplicates_and_decides_nothing(two):
    client, _, a, b, _ = two
    viewer(client)
    assert client.get("/api/duplicates").json()["total"] == 1
    assert {resolve(client, action, "creator", a, b).status_code for action in ("merge", "keep_both", "skip_new", "reopen")} == {403}  # fmt: skip


def test_what_cannot_be_merged(two):
    client, ctx, a, b, _ = two
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        cafe, job = place(s, ws, 1), place(s, ws, 2, entity_type="job")
        elsewhere = Workspace(name="Other")
        s.add(elsewhere)
        s.flush()
        foreign = add_creator(s, elsewhere.id, 50)
        ids = cafe.id, job.id, foreign.id
    assert resolve(client, "merge", "creator", a, a).status_code == 422
    assert resolve(client, "merge", "creator", a, 999).status_code == 404
    assert resolve(client, "merge", "creator", a, ids[2]).status_code == 404
    assert resolve(client, "merge", "entity", ids[0], ids[1]).status_code == 422


# Merging ---------------------------------------------------------------------------------


def test_merging_creators_keeps_every_row_of_both(two):
    client, ctx, a, b, other = two
    with ctx.db.session() as s:
        videos = s.scalar(select(func.count()).select_from(Base.metadata.tables["creator_videos"]).where(text("creator_id IN (:a, :b)")), {"a": a, "b": b})  # fmt: skip
    pair = client.get(f"/api/duplicates?creator_id={a}").json()["pairs"][0]
    assert pair["picks"]["keep"] == a and pair["picks"]["status"] == a  # it has been written to
    answer = resolve(client, "merge", "creator", a, b, picks={"title": b, "metrics": b, "status": b}).json()
    assert answer["id"] == a and answer["ref"] == f"creator:{a}"
    nothing_points_nowhere(ctx)
    with ctx.db.session() as s:
        kept = s.get_one(Creator, a)
        assert s.get(Creator, b) is None
        assert (kept.title, kept.subscribers, kept.discord) == ("Cafe Pixel Live", 44_000, "discord.gg/pixel")
        assert (kept.status, kept.stage) == ("approved", "contacted")  # a message that was sent cannot be unsent
        assert kept.emails == ["hi@pixel.example", "live@pixel.example", "HI@pixel.example "]
        assert kept.links == ["https://pixel.example", "https://shop.example"]
        assert {n.body for n in s.scalars(select(LeadNote).filter_by(creator_id=a))} == {"Prefers Tuesdays", "Streams at night"}  # fmt: skip
        assert len(s.scalars(select(EntityTag).filter_by(creator_id=a)).all()) == 2  # a shared tag only once
        messages = s.scalars(select(OutreachMessage).filter_by(creator_id=a).order_by(OutreachMessage.id)).all()
        assert [m.status for m in messages] == ["sent", "cancelled", "received"]  # nobody gets a second first email
        assert s.scalars(select(PromoCampaign)).one().creator_id == a
        assert s.scalars(select(BrowserSession)).one().creator_id == a
        assert s.scalars(select(FraudEntry)).one().creator_id == a
        edges = {(e.source_id, e.target_id, e.kind) for e in s.scalars(select(CreatorLink))}
        assert edges == {(a, other, "featured"), (other, a, "featured")}  # and none to itself
        assert s.scalars(select(ActivityLog).filter_by(message="Found")).one().data == {"creator_id": a}
        settled = s.scalars(select(DuplicateDismissal)).one()
        assert (settled.first_id, settled.second_id) == (a, other)
        count = select(func.count()).select_from(Base.metadata.tables["creator_videos"]).where(text("creator_id = :a"))
        assert s.scalar(count, {"a": a}) == videos
        log = s.scalars(select(AuditLog).filter_by(action="duplicate_merged")).one()
        assert log.entity_id == str(a) and log.detail["absorbed"] == b and log.detail["moved"]["messages"] == 2
        assert log.detail["before"]["title"] == "Cafe Pixel Live"
    events = client.get(f"/api/creators/{a}/timeline").json()["items"]
    assert "merged" in {e["type"] for e in events}
    assert client.get("/api/duplicates").json()["total"] == 0
    found = client.get("/api/search?q=cafe pixel live").json()["creators"]
    assert [hit["id"] for hit in found] == [a]  # the search index followed


def test_the_source_can_come_from_the_one_that_goes(two):
    client, ctx, a, b, _ = two
    resolve(client, "merge", "creator", a, b, picks={"source": b})
    with ctx.db.session() as s:
        kept = s.get_one(Creator, a)
        assert (kept.platform, kept.platform_id, kept.handle) == ("twitch", "991", "@cafepixel")
        assert kept.url == "https://twitch.tv/cafepixel"
    nothing_points_nowhere(ctx)


def test_one_lead_has_one_decision(admin):
    """Both were decided, one each way. What the other decision had taught and blocked goes with it."""
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        query = s.scalars(select(Query)).first()
        ids = [add_creator(s, ws, n, email="same@x.example", status="pending", query_id=query.id).id for n in (1, 2)]
        was = query.approved, query.rejected
    admin.post(f"/api/creators/{ids[0]}/feedback", json={"action": "approve"})
    admin.post(f"/api/creators/{ids[1]}/feedback", json={"action": "ban", "reason": "LOW_QUALITY_OR_DEAD"})
    with ctx.db.session() as s:
        assert s.scalar(select(func.count()).select_from(FraudEntry)) > 0
    resolve(admin, "merge", "creator", *ids, picks={"status": ids[0]})
    nothing_points_nowhere(ctx)
    with ctx.db.session() as s:
        kept = s.scalars(select(Creator)).one()
        assert kept.status == "approved"
        events = s.scalars(select(FeedbackEvent).order_by(FeedbackEvent.id)).all()
        assert [(e.creator_id, e.action, e.undone) for e in events] == [(kept.id, "approve", False), (kept.id, "ban", True)]  # fmt: skip
        query = s.get_one(Query, kept.query_id)
        assert (query.approved, query.rejected) == (was[0] + 1, was[1])
        assert s.scalar(select(func.count()).select_from(FraudEntry)) == 0
        assert s.scalar(select(func.count()).where(AIFeedbackRule.kind == "penalty")) == 0
    assert admin.post(f"/api/creators/{kept.id}/undo").json()["status"] == "pending"


def test_merging_places_joins_their_conversations(admin):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        mail = {"contacts_json": {"email": "fern@x.example", "phone": ""}}
        a = place(s, ws, 1, title="Fern", city="Lisbon", attributes_json={"rating": 4.5, "wifi": True}, **mail)
        b = place(s, ws, 2, title="Fern Cafe", url="https://fern.example", attributes_json={"rating": 4.7, "hours": "9-5"},
                  contacts_json={"email": "fern@x.example", "phone": "+351 555"}, lat=38.7, lng=-9.1, ai_score=80)  # fmt: skip
        ids = a.id, b.id
    for i in ids:
        admin.post(f"/api/entities/{i}/feedback", json={"action": "approve"})
        assert admin.post(f"/api/entities/{i}/draft").status_code in (200, 201)
    with ctx.db.session() as s:
        assert s.scalar(select(func.count()).where(Creator.platform == "entity")) == 2
        drafts = s.scalar(select(func.count()).select_from(OutreachMessage))
    assert admin.get(f"/api/duplicates?entity_id={ids[0]}").json()["pairs"][0]["reasons"] == ["email"]
    answer = resolve(admin, "merge", "entity", *ids, picks={"details": ids[0]}).json()
    nothing_points_nowhere(ctx)
    with ctx.db.session() as s:
        kept = s.scalars(select(Entity)).one()
        contact = s.scalars(select(Creator).filter_by(platform="entity")).one()
        assert kept.id == answer["id"] and kept.contact_id == contact.id and contact.platform_id == str(kept.id)
        assert kept.attributes_json == {
            "rating": 4.5,
            "wifi": True,
            "hours": "9-5",
        }  # the chosen one wins, gaps are filled
        assert kept.contacts_json["phone"] == "+351 555" and kept.url == "https://fern.example"
        assert (kept.city, kept.lat) == ("Lisbon", 38.7)  # one knew the city, the other where exactly
        states = s.scalars(select(OutreachMessage.status).filter_by(creator_id=contact.id)).all()
        assert len(states) == drafts and states.count("draft") == 1  # one pitch is enough


def test_a_place_takes_over_the_only_conversation(admin):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        ids = [
            place(s, ws, n, url="https://fern.example/a", contacts_json={"email": f"{n}@x.example"}).id for n in (1, 2)
        ]
    admin.post(f"/api/entities/{ids[1]}/feedback", json={"action": "approve"})
    admin.post(f"/api/entities/{ids[1]}/draft")
    resolve(admin, "merge", "entity", *ids)
    nothing_points_nowhere(ctx)
    with ctx.db.session() as s:
        kept = s.scalars(select(Entity)).one()
        contact = s.scalars(select(Creator).filter_by(platform="entity")).one()
        assert kept.status == "approved" and contact.id == kept.contact_id and contact.platform_id == str(kept.id)


def test_choices_cover_every_column():
    """A new column has to be put into one of the groups, or a merge would quietly drop the chosen side's value."""
    from scoutos.leads.merge import CREATOR, ENTITY

    handled = {
        Creator: {c for group in CREATOR.values() for c in group} | {"emails", "links", "person_key", "query_id", "campaign_id", "competitor_id", "source_type"},
        Entity: {c for group in ENTITY.values() for c in group} | {"contacts_json", "attributes_json", "contact_id"},
    }  # fmt: skip
    plain = {"id", "workspace_id", "found_at", "discovered_at", "updated_at", "entity_type"}
    for model, columns in handled.items():
        assert set(model.__table__.columns.keys()) - plain == columns


def test_five_thousand_leads_are_compared_quickly(ctx, workspace):
    import time

    with ctx.db.session() as s:
        s.add_all(Creator(workspace_id=workspace.id, platform_id=f"p{i}", title=f"T{i}", handle=f"h{i}", email=f"{i}@x.example", url=f"https://youtube.com/@h{i}") for i in range(5000))  # fmt: skip
        s.flush()
        began = time.perf_counter()
        assert find(s, workspace.id, "creator") == []
        assert time.perf_counter() - began < 1.5
    assert duplicates.CROWD >= 2
