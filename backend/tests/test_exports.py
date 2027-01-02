"""Exports of chosen columns: the right rows, nothing secret, and nothing that runs in a spreadsheet."""

from __future__ import annotations

import csv
import io
import json

import pytest
from fastapi.testclient import TestClient
from helpers import add_creator
from sqlalchemy import func, select
from test_leads import viewer

from scoutos.core.cells import safe_cell
from scoutos.db.models import AuditLog, Creator, Entity, LeadNote, OutreachMessage, Workspace
from scoutos.ops import exports

NASTY = ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1", "\r=1", "  =1+1", " \t@x", "\n-2", '=HYPERLINK("http://x")']


def ask(client: TestClient, dataset: str = "creators", status: int = 200, **more):
    answer = client.post("/api/exports/stream", json={"dataset": dataset, **more})
    assert answer.status_code == status, answer.text
    return answer


def table(answer) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(answer.content.decode("utf-8-sig"), newline="")))


@pytest.mark.parametrize("value", NASTY)
def test_a_cell_never_becomes_a_formula(value):
    assert safe_cell(value) == f"'{value}"


@pytest.mark.parametrize("value", ["Plain", "a=b", "", "5 - 3", "'=1", "é", 5, -5, 1.5, None, True])
def test_everything_else_stays_as_it_is(value):
    assert safe_cell(value) == value


def test_formulas_are_disarmed_in_csv_and_untouched_in_json(admin):
    with admin.app.state.ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        for number, title in enumerate(NASTY, 1):
            lead = add_creator(s, ws, number, title=title, ai_score=100 - number)
            s.add(LeadNote(workspace_id=ws, creator_id=lead.id, body="=cmd|' /C calc'!A0", pinned=True))
    chosen = {"columns": ["name", "pinned_note", "subscribers"]}
    rows = table(ask(admin, **chosen))
    assert [row["name"] for row in rows] == [f"'{title}" for title in NASTY]
    assert {row["pinned_note"] for row in rows} == {"'=cmd|' /C calc'!A0"} and rows[0]["subscribers"] == "20000"
    plain = ask(admin, format="json", **chosen).json()
    assert [row["name"] for row in plain] == NASTY and plain[0]["subscribers"] == 20_000
    old = admin.get("/api/outreach/export?format=csv")  # the earlier export uses the same protection
    assert old.status_code == 200


def test_excel_mark_and_pretty_are_choices(demo):
    assert ask(demo).content.startswith(b"\xef\xbb\xbfname,platform")
    assert ask(demo, excel_bom=False).content.startswith(b"name,platform")
    short, long = ask(demo, format="json").text, ask(demo, format="json", pretty=True).text
    assert json.loads(short) == json.loads(long) and "\n  {\n    " in long and "\n  {" not in short
    assert ask(demo).headers["content-type"].startswith("text/csv")
    assert "scoutos-creators-" in ask(demo).headers["content-disposition"]


def test_no_column_can_hold_a_secret(demo):
    names = {c["id"] for dataset in exports.COLUMNS for c in exports.columns(dataset)}
    for word in ("password", "secret", "token", "hash", "_enc", "key", "session"):
        assert not [name for name in names if word in name]
    for name in ("password_hash", "telemetry_token_enc", "secrets_enc", "encryption_key", "workspace_id", "id; DROP"):
        assert "no column called" in ask(demo, columns=["name", name], status=422).text
    assert demo.post("/api/exports/stream", json={"dataset": "users"}).status_code == 422


@pytest.mark.parametrize("dataset", ["creators", "entities", "outreach"])
def test_every_column_that_is_offered_exists(demo, dataset):
    """And nothing is read that is not offered."""
    ctx = demo.app.state.ctx
    offered = {c["id"] for c in exports.columns(dataset)}
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        ids = list(s.scalars(select(exports.MODEL[dataset].id).filter_by(workspace_id=ws)))
        found = {key for row in exports.READ[dataset](s, ws, ids) for key in row}
    assert found <= offered
    assert offered - found <= {"decision_note", "decision_reason", "last_contact_at", "reply", "quoted_price", "quoted_currency", "agreed_price"}  # fmt: skip
    answer = demo.post("/api/exports/preview", json={"dataset": dataset}).json()
    assert len(answer["rows"]) == 3 and answer["total"] >= 3
    assert all(set(row) == offered for row in answer["rows"])
    assert {c["group"] for c in answer["columns"]} <= {
        "identity",
        "metrics",
        "evaluation",
        "contacts",
        "outreach",
        "notes",
    }


@pytest.mark.parametrize(
    "filters",
    [
        {"status": "approved", "min_score": 70},
        {"status": "all", "contact": "missing"},
        {"status": "rejected", "integrity": ["verified"], "sort": "newest", "reverse": True},
        {"status": "all", "search": "cinder", "platform": ["youtube"]},
    ],
)
def test_the_current_view_of_creators_is_what_the_queue_shows(demo, filters):
    shown = demo.get("/api/creators", params={**filters, "limit": 100}).json()
    answer = ask(demo, scope="filtered", filters=filters, columns=["id"], format="json").json()
    assert [row["id"] for row in answer][:100] == [item["id"] for item in shown["items"]]
    assert len(answer) == shown["total"] > 0


@pytest.mark.parametrize("filters", [{"type": "place", "status": "all", "city": "Lisbon"}, {"type": "place", "status": "approved", "sort": "title"}])  # fmt: skip
def test_the_current_view_of_places_too(demo, filters):
    shown = demo.get("/api/entities", params={**filters, "limit": 100}).json()
    answer = ask(demo, "entities", scope="filtered", filters=filters, columns=["id", "name"], format="json").json()
    assert [row["id"] for row in answer] == [item["id"] for item in shown["items"]] and answer


def test_a_wrong_filter_is_an_error_and_not_a_larger_file(demo):
    for filters in ({"stauts": "approved"}, {"min_score": 900}, {"status": "nope"}):
        ask(demo, scope="filtered", filters=filters, status=422)
    ask(demo, "outreach", scope="filtered", status=422)
    ask(demo, scope="selected", status=422)


def test_selected_rows_keep_their_order_and_stay_in_the_workspace(demo):
    with demo.app.state.ctx.db.session() as s:
        other = Workspace(name="Other")
        s.add(other)
        s.flush()
        foreign = add_creator(s, other.id, 1, title="Not yours").id
        contact = s.scalar(select(Creator.id).where(Creator.platform == "entity").limit(1))
        mine = list(s.scalars(select(Creator.id).where(Creator.platform != "entity", Creator.workspace_id != other.id).limit(3)))  # fmt: skip
    wanted = [mine[2], foreign, mine[0], 99_999, mine[2], mine[1], *([contact] if contact else [])]
    rows = ask(demo, scope="selected", ids=wanted, columns=["id"], format="json").json()
    assert [row["id"] for row in rows] == [mine[2], mine[0], mine[1]]
    everything = ask(demo, columns=["name"], format="json").text
    assert "Not yours" not in everything


def test_the_outreach_log_of_chosen_leads(demo):
    with demo.app.state.ctx.db.session() as s:
        busy, count = s.execute(select(OutreachMessage.creator_id, func.count()).group_by(OutreachMessage.creator_id).order_by(func.count().desc())).first()  # fmt: skip
    rows = ask(demo, "outreach", scope="selected", ids=[busy], format="json").json()
    assert len(rows) == count and {row["direction"] for row in rows} <= {"in", "out"}


def test_a_large_export_comes_in_pieces(admin):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        ws = s.scalars(select(Workspace)).one().id
        s.add_all(Creator(workspace_id=ws, platform_id=f"p{i}", title=f"T{i}", ai_score=1) for i in range(1100))
    with ctx.db.session() as s:
        ids = exports.ids_of(s, "creators", [Creator.workspace_id == ws], [Creator.id])
    for format in ("csv", "json"):
        plan = exports.Plan(ws, "creators", ids, ["name", "subscribers"], format)
        pieces = list(exports.stream(ctx, plan))
        assert len(pieces) == 6  # the heading or the end, and 1,100 rows in steps of 250
        whole = b"".join(pieces).decode("utf-8-sig")
        names = [r["name"] for r in (csv.DictReader(io.StringIO(whole)) if format == "csv" else json.loads(whole))]
        assert names == [f"T{i}" for i in range(1100)]
    empty = exports.Plan(ws, "creators", [], ["name"], "json", pretty=True)
    assert json.loads(b"".join(exports.stream(ctx, empty))) == []


def test_the_link_works_twice_and_only_for_who_asked(demo):
    made = demo.post("/api/exports/prepare", json={"dataset": "entities", "format": "json"}).json()
    first, again = (demo.get(f"/api/exports/file/{made['token']}") for _ in range(2))
    assert first.status_code == 200 and first.content == again.content and len(first.json()) == made["total"]
    assert made["name"].endswith(".json") and first.headers["cache-control"] == "no-store"
    with demo.app.state.ctx.db.session() as s:
        row = s.scalars(select(AuditLog).filter_by(action="export.create").order_by(AuditLog.id)).first()
        assert row.detail["rows"] == made["total"] and "name" in row.detail["columns"]
        assert s.scalar(select(func.count(Entity.id))) == made["total"]
    viewer(demo)
    assert demo.get(f"/api/exports/file/{made['token']}").status_code == 404
    assert ask(demo, "entities", format="json").status_code == 200  # whoever may look may also take a copy
    assert demo.get("/api/exports/file/nothing").status_code == 404
