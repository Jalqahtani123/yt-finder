"""One search box for creators, places, notes and drafts."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from helpers import add_creator
from sqlalchemy import select

from scoutos.db import search_index
from scoutos.db.models import Entity, LeadNote, OutreachMessage, Tag, Workspace
from scoutos.leads import tags
from scoutos.leads.search import phrase, snippet


@pytest.fixture
def full(admin: TestClient):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace.id)).one()
        a = add_creator(s, ws, 1, title="Café Lantern", handle="@cafelantern", email="hello@lantern.example")
        b = add_creator(s, ws, 2, title="Old Harbour Lanterns", handle="@harbour", email="", status="filtered")
        place = Entity(
            workspace_id=ws, entity_type="place", external_id="1", source_plugin="x", title="Fern House", city="Porto",
            subtitle="Board game cafe", status="pending", ai_score=80, lat=1.0, lng=2.0,
            contacts_json={"email": "book@fernhouse.example"}, attributes_json={"address": "12 Rua do Almada"},
        )  # fmt: skip
        s.add(place)
        s.flush()
        s.add_all([
            LeadNote(workspace_id=ws, creator_id=a.id, body="Was billed twice in May. " * 9 + "Prefers mornings."),
            LeadNote(workspace_id=ws, entity_id=place.id, body="Asked about wholesale"),
            OutreachMessage(workspace_id=ws, creator_id=a.id, subject="A winter idea", body="Dear you", status="draft"),
            OutreachMessage(workspace_id=ws, creator_id=a.id, subject="An old winter", body="Dear you", status="sent"),
        ])  # fmt: skip
        tag = Tag(workspace_id=ws, name="Autumn push", slug="autumn-push")
        s.add(tag)
        s.flush()
        tags.put(s, tag, "entity_id", place.id)
        other = Workspace(name="Other")
        s.add(other)
        s.flush()
        add_creator(s, other.id, 7, title="Lantern Spy")
        assert b.id
    return admin


def found(client: TestClient, q: str, **more) -> list[tuple[str, str]]:
    answer = client.get("/api/search", params={"q": q, **more})
    assert answer.status_code == 200, answer.text
    groups = ("creators", "entities", "notes", "drafts")
    return [(i["kind"], i["title"]) for group in groups for i in answer.json()[group]]


def test_words_find_every_kind_and_only_this_workspace(full):
    assert found(full, "lantern") == [("creator", "Café Lantern")]  # not the filtered one, not the other workspace's
    assert found(full, "cafe") == [("creator", "Café Lantern"), ("entity", "Fern House")]  # accents do not matter
    assert found(full, "board ga") == [("entity", "Fern House")]
    assert found(full, "billing") == [("note", "Café Lantern")]  # another form of "billed"
    assert found(full, "winter") == [("draft", "A winter idea")]  # what was sent is no draft
    assert found(full, "autumn") == [("entity", "Fern House")]  # by its tag
    assert found(full, "porto") == found(full, "almada") == [("entity", "Fern House")]
    assert found(full, "") == found(full, "   ") == []
    assert found(full, "wholesale", types="creator,draft") == []
    assert full.get("/api/search?q=x&types=secrets").status_code == 422


def test_the_answer_says_how_it_was_found(full):
    assert full.get("/api/search?q=lantern").json()["engine"] == "fts5"
    answer = full.get("/api/search?q=@lantern&types=note").json()
    assert answer == {"creators": [], "entities": [], "notes": [], "drafts": [], "engine": "like"}


def test_addresses_and_single_letters(full):
    assert found(full, "@lantern.example") == [("creator", "Café Lantern")]
    assert found(full, "book@fern") == [("entity", "Fern House")]
    assert ("creator", "Café Lantern") in found(full, "c")
    assert not [kind for kind, _ in found(full, "e") if kind in ("note", "draft")]
    assert found(full, "100%") == found(full, "_") == found(full, "\\") == []  # not wildcards


@pytest.mark.parametrize("typed", ['"', '" OR *', "a* OR b", "NEAR(a b)", "title:x", "(", "()", "*", "^lan", "-lantern", "lantern AND", "{a b}:c", "';--", "a\x00b", "AND", "NOT", "+", "💡"])  # fmt: skip
def test_nothing_typed_is_an_operator(full, typed):
    assert full.get("/api/search", params={"q": typed}).status_code == 200


def test_a_name_that_starts_like_it_comes_first(full):
    ctx = full.app.state.ctx
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace.id)).first()
        add_creator(s, ws, 3, title="Zed plays Umber Umber Umber", handle="@umber", ai_score=99)
        add_creator(s, ws, 4, title="Umber Loops", handle="@loops", ai_score=1)
    assert [title for _, title in found(full, "umb")] == ["Umber Loops", "Zed plays Umber Umber Umber"]


def test_without_the_index_it_still_finds(full, monkeypatch):
    monkeypatch.setattr(search_index, "ready", lambda _: False)
    assert found(full, "lantern") == [("creator", "Café Lantern")]
    assert found(full, "winter") == [("draft", "A winter idea")]


def test_phrase_and_snippet():
    assert phrase("quiet pix") == '"quiet"* "pix"*' and phrase("x") is None and phrase("a@b") is None
    text = "word " * 50 + "the needle here " + "word " * 50
    piece = snippet(text, "needle")
    assert "needle" in piece and piece.startswith("…") and piece.endswith("…") and len(piece) < 150
    assert snippet("short", "nothing") == "short"
