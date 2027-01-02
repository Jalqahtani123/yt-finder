"""What the health page says, and the two repairs it offers."""

from __future__ import annotations

import time
from datetime import timedelta

from sqlalchemy import select, text
from test_leads import viewer

from scoutos.core.clock import utcnow
from scoutos.db import search_index
from scoutos.db.models import Creator, Workspace
from scoutos.ops.scheduler import TICK_SECONDS, Scheduler


def facts(client):
    return client.get("/api/system/diagnostics").json()


def test_sizes_backups_and_the_key(admin):
    ctx = admin.app.state.ctx
    before = facts(admin)
    assert before["backup"] == {"latest": None, "count": 0, "bytes": 0}
    assert before["storage"]["database"] > 0 and before["storage"]["free"] >= 0
    assert before["database_bytes"] == sum(before["storage"][k] for k in ("database", "wal", "shm"))
    assert before["mode"] in ("source", "docker", "image") and before["search"]["engine"] == "fts5"
    made = admin.post("/api/backups").json()
    after = facts(admin)["backup"]
    assert after["latest"][:19] == made["created_at"][:19] and (after["count"], after["bytes"]) == (1, made["size"])
    assert after["bytes"] > 0 and ctx.settings.backup_dir.is_dir()


def test_the_key_is_only_ever_yes_or_no(admin):
    ctx = admin.app.state.ctx
    key = ctx.settings.encryption_key
    answer = admin.get("/api/system/diagnostics")
    assert answer.json()["encryption_key"] is True
    assert key and key not in answer.text and key[:12] not in answer.text
    ctx.settings.encryption_key = ""
    path = ctx.settings.data_dir / ".encryption_key"
    path.unlink(missing_ok=True)
    assert facts(admin)["encryption_key"] is False  # the next start would make a new one, and lose every credential
    path.write_text("not a key")
    assert facts(admin)["encryption_key"] is False and "not a key" not in admin.get("/api/system/diagnostics").text
    path.write_text(key)
    assert facts(admin)["encryption_key"] is True


def test_plugins_are_counted(admin):
    found = facts(admin)["plugins"]
    assert found["installed"] >= found["enabled"] > 0 and found["errors"] == 0


def test_a_checkpoint_gives_the_disk_space_back(admin):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        workspace = s.scalars(select(Workspace)).one()
        for i in range(400):
            s.add(Creator(workspace_id=workspace.id, platform_id=f"p{i}", title=f"T{i}", description="x" * 2000))
    grown = facts(admin)["storage"]["wal"]
    assert grown > 100_000
    answer = admin.post("/api/system/checkpoint").json()
    assert answer["wal_before_bytes"] >= grown and answer["wal_after_bytes"] == 0 and answer["busy"] == 0
    assert facts(admin)["storage"]["database"] > 400 * 2000  # the rows are in the database file now


def test_a_checkpoint_says_when_someone_is_in_the_way(admin, monkeypatch):
    ctx = admin.app.state.ctx
    plain = ctx.db.checkpoint
    monkeypatch.setattr(ctx.db, "checkpoint", lambda wait=True, patience=30: plain(wait, 0))  # do not wait in a test
    with ctx.db.session() as s:
        s.execute(text("BEGIN"))
        s.scalars(select(Workspace)).all()  # still reading an older state
        with ctx.db.session() as other:
            other.add(Creator(workspace_id=other.scalars(select(Workspace)).one().id, platform_id="x", title="New"))
        assert admin.post("/api/system/checkpoint").json()["busy"] == 1
    assert admin.post("/api/system/checkpoint").json()["busy"] == 0


def test_a_broken_search_index_is_noticed_and_built_again(demo):
    ctx = demo.app.state.ctx
    assert facts(demo)["search"]["ok"] is True
    with ctx.db.session() as s:  # the index forgets a creator without being told
        row = s.scalars(select(Creator).where(Creator.title.startswith("Cinder"))).first()
        words = {"id": row.id, "t": row.title, "h": row.handle, "e": row.email}
        s.execute(text("INSERT INTO creators_fts(creators_fts, rowid, title, handle, email) VALUES ('delete', :id, :t, :h, :e)"), words)  # fmt: skip
    ctx.services.pop("search_state")
    assert facts(demo)["search"]["ok"] is False
    answer = demo.post("/api/system/rebuild-fts").json()
    assert answer == {"ok": True, "tables_rebuilt": list(search_index.tables())}
    assert facts(demo)["search"]["ok"] is True
    assert row.id in {hit["id"] for hit in demo.get("/api/search?q=cinder").json()["creators"]}
    with ctx.db.session() as s:  # and it follows changes again
        s.get_one(Creator, row.id).title = "Marigold"
    assert [hit["id"] for hit in demo.get("/api/search?q=marigold").json()["creators"]] == [row.id]


def test_the_scheduler_says_how_it_is(admin, monkeypatch):
    ctx = admin.app.state.ctx
    assert facts(admin)["scheduler"]["state"] == "paused"  # switched off in the tests
    worker = ctx.services["scheduler"] = Scheduler(ctx)
    monkeypatch.setattr(Scheduler, "alive", property(lambda self: True))
    assert facts(admin)["scheduler"]["state"] == "running"
    worker._beat = time.monotonic() - 3 * TICK_SECONDS - 1
    found = facts(admin)["scheduler"]
    assert found["state"] == "stalled" and found["age_seconds"] >= 3 * TICK_SECONDS
    worker._run("backup", timedelta(0), utcnow(), lambda: None)
    found = facts(admin)["scheduler"]
    assert (found["state"], found["job"]) == ("running", "") and found["age_seconds"] < TICK_SECONDS
    monkeypatch.setattr(Scheduler, "alive", property(lambda self: False))
    assert facts(admin)["scheduler"]["state"] == "stalled"
    ctx.services.pop("scheduler")


def test_only_an_administrator_sees_or_repairs(admin):
    viewer(admin)
    for method, path in (("get", "diagnostics"), ("post", "checkpoint"), ("post", "rebuild-fts")):
        assert getattr(admin, method)(f"/api/system/{path}").status_code == 403
