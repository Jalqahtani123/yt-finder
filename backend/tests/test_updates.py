"""Updates: what is newer, what each kind of installation is told, and that data is copied before it is changed."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import httpx
import pytest
from alembic import command
from conftest import PASSWORD, make_settings
from fastapi.testclient import TestClient

from scoutos import __version__
from scoutos.context import AppContext
from scoutos.db.migrate import alembic_config, pending, upgrade
from scoutos.integrations import oauth
from scoutos.main import create_app
from scoutos.ops.updates import newer


def release(tag="v9.1.0", status=200, page="https://github.com/a/b/releases/tag/v9.1.0"):
    body = {"tag_name": tag, "html_url": page, "published_at": "2026-01-01T00:00:00Z"}
    return httpx.Response(status, json=body, request=httpx.Request("GET", "https://api.github.com"))


@pytest.fixture
def server(tmp_path):
    """The app as an administrator sees it. `answers` holds GitHub's replies, `asked` what was requested."""
    settings = make_settings(tmp_path, update_repository="someone/scoutos", desktop=True)
    ctx = AppContext.build(settings)
    with TestClient(create_app(settings, ctx)) as client:
        client.post("/api/auth/setup", json={"username": "owner", "password": PASSWORD})
        client.post(
            "/api/workspaces",
            json={"name": "Main", "preset": "custom", "product_name": "X", "target_languages": ["en"]},
        )
        client.ctx, client.answers, client.asked = ctx, [release()], []

        def get(url, **_):
            client.asked.append(url)
            answer = client.answers[min(len(client.asked), len(client.answers)) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        ctx.http.get = get
        yield client


@pytest.mark.parametrize(
    ("candidate", "current", "expected"),
    [("1.2.0", "1.1.0", True), ("v1.10.0", "1.9.9", True), ("1.1.0", "1.1.0", False), ("1.0.9", "1.1.0", False),
     ("2.0", "1.9.9", True), ("nightly", "1.1.0", False), ("", "1.1.0", False), ("2.0.0-rc1", "1.1.0", False)],
)  # fmt: skip
def test_which_version_is_newer(candidate, current, expected):
    assert newer(candidate, current) is expected


def test_github_is_asked_once_and_on_request(server):
    first = server.get("/api/updates").json()
    assert (first["current"], first["latest"], first["available"]) == (__version__, "9.1.0", True)
    assert server.asked == ["https://api.github.com/repos/someone/scoutos/releases/latest"]
    server.get("/api/updates")
    assert len(server.asked) == 1
    server.answers = [release(f"v{__version__}")]
    assert server.post("/api/updates/check").json()["available"] is False and len(server.asked) == 2


def test_problems_are_explained_and_never_offer_anything(server):
    for answer, error in (
        (httpx.ConnectError("offline"), "GitHub did not answer"),
        (release(status=500), "GitHub did not answer"),
        (release(page="https://evil.test/x"), "no usable version"),
        (release("latest"), "no usable version"),
        (release(status=404), ""),  # nothing published yet
    ):
        server.answers = [answer]
        data = server.post("/api/updates/check").json()
        assert error in data["error"] and bool(data["error"]) == bool(error) and not data["available"]


@pytest.mark.parametrize(
    ("image", "commands"),
    [("", ["./update.sh"]), ("x/scoutos", ["./update.sh", "docker compose pull && docker compose up -d"])],
)
def test_docker_shows_the_command(server, monkeypatch, image, commands):
    server.ctx.settings.desktop = False
    monkeypatch.setenv("SCOUTOS_IMAGE", image)
    monkeypatch.setattr("scoutos.ops.updates.in_docker", lambda: True)
    data = server.get("/api/updates").json()
    assert data["commands"] == commands and not data["can_install"]
    assert server.post("/api/updates/install").status_code == 409


def test_the_desktop_app_installs_only_after_a_backup(server, monkeypatch):
    told = []
    server.ctx.services["desktop_update"] = lambda: told.append(list(server.ctx.settings.backup_dir.glob("*.db")))
    assert server.get("/api/updates").json()["can_install"]
    assert server.post("/api/updates/install").json()["progress"]["state"] == "checking"
    assert len(told) == 1 and len(told[0]) == 1  # the backup was there before the window was told
    assert server.post("/api/updates/install").status_code == 409  # already running

    updates = server.ctx.services["updates"]
    updates.report("failed", message="no")
    monkeypatch.setattr("scoutos.ops.updates.create_backup", lambda ctx: 1 / 0)
    refused = server.post("/api/updates/install")
    assert refused.status_code == 409 and "nothing was changed" in refused.json()["detail"] and len(told) == 1


def test_only_administrators_can_update(server):
    server.post("/api/auth/users", json={"username": "helper", "password": PASSWORD, "role": "REVIEWER"})
    server.post("/api/auth/logout")
    assert server.post("/api/auth/login", json={"username": "helper", "password": PASSWORD}).status_code == 200
    assert server.post("/api/updates/install").status_code == 403
    assert server.post("/api/updates/check").status_code == 403


def test_a_backup_is_made_before_the_database_changes(tmp_path):
    settings = make_settings(tmp_path)
    ctx = AppContext.build(settings)
    assert not pending(ctx.db)  # a new database has nothing to lose
    with ctx.db.engine.begin() as connection:
        config = alembic_config(str(ctx.db.engine.url))
        config.attributes["connection"] = connection
        command.upgrade(config, "0002")
    assert pending(ctx.db)
    with TestClient(create_app(settings, ctx)):
        pass
    copies = list(settings.backup_dir.glob("scoutos-*.db"))
    assert len(copies) == 1
    with closing(sqlite3.connect(copies[0])) as old, closing(sqlite3.connect(settings.database_path)) as new:
        version = "SELECT version_num FROM alembic_version"
        assert old.execute(version).fetchone() == ("0002",) and new.execute(version).fetchone() > ("0002",)


def test_without_a_backup_the_database_is_not_touched(tmp_path, monkeypatch):
    settings = make_settings(tmp_path)
    ctx = AppContext.build(settings)
    upgrade(ctx.db)
    monkeypatch.setattr("scoutos.main.pending", lambda db: True)
    monkeypatch.setattr("scoutos.main.create_backup", lambda ctx: 1 / 0)
    monkeypatch.setattr("scoutos.main.upgrade", lambda db: pytest.fail("changed without a backup"))
    with pytest.raises(ZeroDivisionError), TestClient(create_app(settings, ctx)):
        pass
    ctx.close()


def test_desktop_sign_in_returns_through_another_browser(server):
    """The person's own browser has no ScoutOS cookie. Only the desktop app accepts the signed state instead."""
    with server.ctx.db.session() as s:
        from scoutos.db.models import User

        user = s.query(User).one()
        credentials = {"client_id": "x", "client_secret": "y"}
        url = oauth.authorize_url(server.ctx, user.workspace_id, user.id, "gmail", credentials)
    state = httpx.URL(url).params["state"]
    server.cookies.clear()
    back = "/api/oauth/callback/gmail"
    answer = server.get(back, params={"state": state, "error": "denied"}, follow_redirects=False)
    assert answer.status_code == 200 and "go back to ScoutOS" in answer.text
    assert server.get(back, params={"state": "forged", "code": "1"}).status_code == 401
    server.ctx.settings.desktop = False
    assert server.get(back, params={"state": state, "code": "1"}).status_code == 401
