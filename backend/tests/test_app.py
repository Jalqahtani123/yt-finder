from __future__ import annotations

import time

from conftest import PASSWORD, make_settings
from fastapi.testclient import TestClient

from scoutos.context import AppContext
from scoutos.db.models import Creator, Query
from scoutos.demo.source import DemoSource
from scoutos.discovery.engine import ScoutEngine
from scoutos.main import create_app


def wait_for(check, timeout=15.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := check():
            return value
        time.sleep(0.05)
    raise AssertionError("timed out")


def test_first_run_flow(client: TestClient):
    state = client.get("/api/auth/state").json()
    assert state["needs_setup"] and state["user"] is None
    assert client.get("/api/dashboard").status_code == 401
    assert client.post("/api/auth/setup", json={"username": "owner", "password": "short"}).status_code == 422
    client.post("/api/auth/setup", json={"username": "owner", "password": PASSWORD})
    assert client.post("/api/auth/setup", json={"username": "evil", "password": PASSWORD}).status_code == 409
    assert client.get("/api/auth/state").json()["needs_onboarding"]
    assert client.get("/api/dashboard").status_code == 409
    presets = client.get("/api/presets").json()
    assert [p["id"] for p in presets] == ["gaming", "indie_games", "saas", "ecommerce", "custom"]
    made = client.post(
        "/api/workspaces",
        json={
            "name": "Server",
            "preset": "gaming",
            "focus": ["pvp"],
            "target_languages": ["EN"],
            "target_regions": ["us"],
        },
    )
    assert made.status_code == 201 and made.json()["target_regions"] == ["US"]
    assert "crystal pvp" in made.json()["keywords"] and "minecraft smp" not in made.json()["keywords"]
    done = client.patch(f"/api/workspaces/{made.json()['id']}", json={"onboarded": True})
    assert done.json()["onboarded"] and not client.get("/api/auth/state").json()["needs_onboarding"]


def test_login_throttle_and_session_revocation(admin: TestClient):
    admin.post("/api/auth/logout")
    for _ in range(5):
        assert admin.post("/api/auth/login", json={"username": "owner", "password": "bad"}).status_code == 401
    assert admin.post("/api/auth/login", json={"username": "owner", "password": PASSWORD}).status_code == 429


def test_roles(admin: TestClient):
    for name, role in (("rev", "REVIEWER"), ("viewer", "READ_ONLY")):
        made = admin.post("/api/auth/users", json={"username": name, "password": PASSWORD, "role": role})
        assert made.status_code == 201
    owner_id = admin.get("/api/auth/users").json()[0]["id"]
    assert admin.patch(f"/api/auth/users/{owner_id}", json={"role": "REVIEWER"}).status_code == 409
    admin.post("/api/auth/login", json={"username": "viewer", "password": PASSWORD})
    assert admin.get("/api/dashboard").status_code == 200
    assert admin.post("/api/engine/run-once").status_code == 403
    admin.post("/api/auth/login", json={"username": "rev", "password": PASSWORD})
    assert admin.post("/api/engine/run-once").status_code == 409  # allowed, but nothing is connected
    assert admin.get("/api/auth/users").status_code == 403


def test_cross_site_posts_are_refused(admin: TestClient):
    evil = admin.post("/api/engine/pause", headers={"Origin": "https://evil.example"})
    assert evil.status_code == 403
    assert admin.post("/api/engine/pause", headers={"Origin": "http://testserver"}).status_code == 200


def test_engine_explains_missing_key(admin: TestClient):
    reply = admin.post("/api/engine/start")
    assert reply.status_code == 409 and "YouTube API key" in reply.json()["detail"]


def test_demo_needs_no_keys_and_runs_a_live_cycle(demo: TestClient):
    before = demo.get("/api/dashboard").json()
    assert before["kpis"]["total_found"] == 96 and before["kpis"]["pending"] == 16
    assert before["kpis"]["approved"] > 0 and before["kpis"]["precision"]
    assert len(before["trends"]) == 30 and before["reasons"] and before["quota"]["search"]["used"] == 23
    assert demo.post("/api/engine/run-once").status_code == 200

    def finished():
        now = demo.get("/api/dashboard").json()
        return now if any(a["kind"] == "cycle" for a in now["activity"]) else None

    after = wait_for(finished)
    assert after["quota"]["search"]["used"] == 24
    assert after["kpis"]["total_found"] > 96


def test_seed_flag_creates_demo_and_first_visitor_claims_it(tmp_path):
    with TestClient(create_app(make_settings(tmp_path, seed_demo_data=True))) as client:
        assert client.get("/api/auth/state").json()["needs_setup"]
        made = client.post("/api/onboarding/demo", json={}).json()
        assert made["generated_password"] and made["workspace"]["is_demo"]
        client.cookies.clear()
        assert client.post("/api/onboarding/demo", json={}).status_code == 401
        login = {"username": "demo", "password": made["generated_password"]}
        assert client.post("/api/auth/login", json=login).status_code == 200


def test_health_and_unknown_paths(client: TestClient):
    body = client.get("/api/health").json()
    assert body["status"] in ("ok", "degraded") and body["checks"]["database"] == "ok"
    assert client.get("/api/nope").status_code == 404
    assert client.get("/docs").status_code == 200


def test_integration_save_masks_and_validates(admin: TestClient):
    assert admin.put("/api/integrations/youtube", json={"values": {}}).status_code == 422
    saved = admin.put("/api/integrations/youtube", json={"values": {"api_key": "abcdefghijklmnop"}}).json()
    assert saved["values"]["api_key"].endswith("mnop") and "abcdefgh" not in str(saved)
    kept = admin.put("/api/integrations/youtube", json={"values": {"api_key": ""}})
    assert kept.status_code == 200  # an empty secret keeps the stored one


def test_engine_cycle_saves_scored_creators_and_deduplicates(tmp_path):
    ctx = AppContext.build(make_settings(tmp_path))
    from scoutos.db.migrate import upgrade
    from scoutos.presets.loader import create_workspace

    upgrade(ctx.db)
    with ctx.db.session() as s:
        workspace = create_workspace(s, name="W", preset_id="indie_games", target_languages=["en"])
    ctx.source_factory = lambda c, w: DemoSource(w, c.quota(w.id))
    engine = ScoutEngine(ctx)
    result = engine.cycle(workspace.id)
    with ctx.db.session() as s:
        rows = s.query(Creator).all()
        query = s.query(Query).filter(Query.runs == 1).one()
        assert len(rows) == result.queued + result.filtered and query.found == result.queued
        assert all(0 <= r.ai_score <= 100 and r.committee["scout"] for r in rows)
        ids = [r.platform_id for r in rows]
    from scoutos.discovery.pipeline import Pipeline

    assert Pipeline(ctx, workspace, DemoSource(workspace)).evaluate_ids(ids).new == 0
    ctx.close()


def test_scripts_are_compressed_and_data_is_not(tmp_path, monkeypatch):
    (tmp_path / "web" / "assets").mkdir(parents=True)
    (tmp_path / "web" / "assets" / "app-1.js").write_text("const scout = 1;\n" * 500)
    (tmp_path / "web" / "index.html").write_text("<p>page</p>" * 500)
    monkeypatch.setattr("scoutos.main.STATIC", tmp_path / "web")
    for desktop in (False, True):
        settings = make_settings(tmp_path / str(desktop), desktop=desktop)
        with TestClient(create_app(settings)) as client:
            script = client.get("/assets/app-1.js")
            assert script.text.startswith("const scout") and "immutable" in script.headers["cache-control"]
            assert script.headers.get("content-encoding") == (None if desktop else "gzip")
            assert "content-encoding" not in client.get("/assets/app-1.js", headers={"Accept-Encoding": ""}).headers
            for path in ("/", "/api/health", "/openapi.json"):
                assert "content-encoding" not in client.get(path).headers
