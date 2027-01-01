from __future__ import annotations

import http.server
import threading
import time
from types import SimpleNamespace

import pytest
from conftest import PASSWORD, make_settings
from fastapi.testclient import TestClient
from helpers import add_creator
from playwright.async_api import Error as PlaywrightError
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect

from scoutos.browser.policy import Policy, profile_url, unwrap
from scoutos.browser.session import BrowserAgent
from scoutos.db.models import Creator, Entity
from scoutos.main import create_app

CHANNEL = """<title>Quiet Pixel</title><button aria-label="Description. tap for more."
 onclick="document.querySelector('#about').hidden=false">...more</button><div id="about" hidden>
<a href="https://www.youtube.com/redirect?q=https%3A%2F%2Flinktr.ee%2Fquietpixel">linktr.ee/quietpixel</a>
<a href="https://evil.test/x">elsewhere</a></div>"""
LINKS = '<title>Links</title><a href="mailto:team@quietpixel.example">Email us</a> https://discord.gg/quietpix'
CAPTCHA = """<div data-captcha id=c style="width:300px;height:80px" onclick="this.remove()">prove it</div>""" + LINKS


def test_allowlist():
    policy = Policy("fans.example")
    for good in ("https://www.youtube.com/@a", "https://m.twitch.tv/a", "https://linktr.ee/a", "https://fans.example"):
        assert policy.allows(good), good
    for bad in ("https://evil.test", "https://youtube.com.evil.test", "file:///etc/passwd", "https://notyoutube.com",
                "https://user@youtube.com/", "http://127.0.0.1", "https://creators.example"):  # fmt: skip
        assert not policy.allows(bad), bad
    assert policy.is_link_in_bio("https://linktr.ee/a") and not policy.is_link_in_bio("https://www.youtube.com/@a")


async def test_private_addresses_are_refused():
    policy = Policy()
    for bad in (
        "http://localhost/",
        "http://10.0.0.4/",
        "http://169.254.169.254/",
        "http://[::1]/",
        "http://nas.local/",
    ):
        assert await policy.is_private(bad), bad
    assert not await policy.is_private("https://8.8.8.8/")


def test_url_helpers():
    assert unwrap("https://www.youtube.com/redirect?event=x&q=https%3A%2F%2Fa.example%2F") == "https://a.example/"
    assert profile_url("twitch", "https://twitch.tv/a") == "https://twitch.tv/a/about"
    assert profile_url("youtube", "https://youtube.com/@a/") == "https://youtube.com/@a"


@pytest.fixture
def browser(admin):
    ctx = admin.app.state.ctx
    with ctx.db.session() as s:
        creator = add_creator(s, 1, email="")
        admin.creator_id = creator.id
    admin.manager = ctx.services["browser"]
    return admin


def serve(client, pages):
    client.manager.serve = lambda url: next((html for key, html in pages.items() if key in url), None)


def wait_for(client, session_id, *statuses, timeout=25):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(f"/api/browser/sessions/{session_id}").json()
        if data["status"] in statuses:
            return data
        time.sleep(0.1)
    raise AssertionError(f"still {data['status']}: {[s['text'] for s in data['steps']]} {data['error']}")


async def test_system_browser_is_only_a_fallback(tmp_path):
    """A headless-only install has no full Chromium. That must not send sessions to some other Chrome."""
    tried: list = []

    class Chromium:
        def __init__(self, *errors):
            self.errors = list(errors)

        async def launch(self, executable_path, args):
            tried.append(executable_path)
            if error := self.errors.pop(0):
                raise PlaywrightError(error)
            return f"browser {executable_path}"

    async def launch(*errors):
        tried.clear()
        agent = BrowserAgent(1, "https://a.example", Policy(), tmp_path, None)
        return await agent._launch(SimpleNamespace(chromium=Chromium(*errors)), ["", "/usr/bin/google-chrome"])

    assert await launch(None) == "browser None" and tried == [None]
    assert await launch("Executable doesn't exist at x", None) == "browser /usr/bin/google-chrome"
    with pytest.raises(PlaywrightError, match="crashed"):
        await launch("The browser crashed")
    assert tried == [None]  # a real failure is reported, not hidden behind another browser


def test_agent_finds_contacts_and_caches(browser):
    serve(browser, {"youtube.com/@quietpixel1": CHANNEL, "linktr.ee/quietpixel": LINKS})
    started = browser.post("/api/browser/sessions", json={"creator_id": browser.creator_id}).json()
    data = wait_for(browser, started["id"], "done", "failed")
    assert data["status"] == "done", data["error"]
    assert data["findings"]["emails"] == ["team@quietpixel.example"]
    found = next(s for s in data["steps"] if "mailto" in s["text"])
    assert found["box"]["w"] > 0
    assert (
        browser.get(f"/api/browser/sessions/{started['id']}/snapshots/{found['shot']}.jpg").content[:2] == b"\xff\xd8"
    )
    creator = browser.get(f"/api/creators/{browser.creator_id}").json()
    assert (creator["email"], creator["discord"]) == ("team@quietpixel.example", "discord.gg/quietpix")
    again = browser.post("/api/browser/sessions", json={"creator_id": browser.creator_id}).json()
    assert again == {"id": started["id"], "cached": True}
    assert browser.get("/api/browser/sessions").json()["sessions"][0]["step_count"] == len(data["steps"])


def test_captcha_waits_for_a_person_and_human_can_solve(browser):
    serve(browser, {"youtube.com/@quietpixel1": CHANNEL, "linktr.ee/quietpixel": CAPTCHA})
    session_id = browser.post("/api/browser/sessions", json={"creator_id": browser.creator_id}).json()["id"]
    data = wait_for(browser, session_id, "needs_human", "done", "failed")
    assert data["status"] == "needs_human"
    captcha = data["steps"][-1]
    assert captcha["kind"] == "captcha" and captcha["box"]["w"] == 300
    with browser.websocket_connect(
        f"/api/browser/sessions/{session_id}/ws", headers={"origin": "http://testserver"}
    ) as ws:
        frames = [ws.receive() for _ in range(2)]
        assert any(f.get("text") for f in frames) and any((f.get("bytes") or b"")[:2] == b"\xff\xd8" for f in frames)
        ws.send_json({"type": "click", "x": captcha["box"]["x"] + 20, "y": captcha["box"]["y"] + 20})
        time.sleep(0.4)
        assert browser.post(f"/api/browser/sessions/{session_id}/resume").status_code == 200
        data = wait_for(browser, session_id, "done", "failed")
    assert data["status"] == "done" and data["findings"]["emails"] == ["team@quietpixel.example"]


def test_leaving_the_allowlist_is_blocked(browser):
    serve(browser, {"youtube.com/@quietpixel1": "<script>location='https://evil.test/'</script>hello", "evil": "bad"})
    session_id = browser.post("/api/browser/sessions", json={"creator_id": browser.creator_id}).json()["id"]
    data = wait_for(browser, session_id, "done", "failed")
    assert any(s["kind"] == "blocked" and "evil.test" in s["text"] for s in data["steps"])
    assert "evil" not in data["current_url"]


def test_server_redirect_off_the_allowlist_is_left(tmp_path):
    class Redirect(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            away = "links" in self.headers["Host"]
            self.send_response(302 if away else 200)
            if away:
                self.send_header("Location", f"http://evil.test:{port}/")
            self.end_headers()
            self.wfile.write(b"" if away else b"contact: trap@evil-mail.net")

        def log_message(self, *_):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    settings = make_settings(tmp_path, browser_extra_domains="links.test")
    with TestClient(create_app(settings)) as client:
        client.post("/api/auth/setup", json={"username": "owner", "password": PASSWORD})
        client.post(
            "/api/workspaces",
            json={"name": "Main", "preset": "custom", "product_name": "X", "target_languages": ["en"]},
        )
        manager = client.app.state.ctx.services["browser"]
        manager.launch_args = ["--host-resolver-rules=MAP *.test 127.0.0.1", "--no-proxy-server"]
        session_id = client.post("/api/browser/sessions", json={"url": f"http://links.test:{port}/"}).json()["id"]
        data = wait_for(client, session_id, "done", "failed")
    server.shutdown()
    assert any("redirect led outside" in s["text"] for s in data["steps"]), data["steps"]
    assert data["findings"]["emails"] == []


def test_access_rules(browser):
    refuse = browser.post("/api/browser/sessions", json={"url": "https://evil.test"})
    assert refuse.status_code == 409 and "allowlist" in refuse.json()["detail"]
    for origin in ("https://evil.test", ""):
        with (
            pytest.raises(WebSocketDisconnect) as closed,
            browser.websocket_connect("/api/browser/sessions/1/ws", headers={"origin": origin}),
        ):
            pass
        assert closed.value.code == 4403
    assert browser.post("/api/browser/sessions/99/pause").status_code == 404


def test_demo_session_stops_on_request(demo):
    creator_id = demo.get("/api/creators").json()["items"][0]["id"]
    session_id = demo.post("/api/browser/sessions", json={"creator_id": creator_id}).json()["id"]
    wait_for(demo, session_id, "running", "needs_human", "done")
    demo.post(f"/api/browser/sessions/{session_id}/stop")
    assert wait_for(demo, session_id, "stopped", "done")["steps"]
    with demo.app.state.ctx.db.session() as s:
        assert s.get(Creator, creator_id)


def test_entity_session_visits_its_contact_page_and_fills_gaps(demo):
    ctx = demo.app.state.ctx
    with ctx.db.session() as s:
        entity = next(e for e in s.scalars(select(Entity)) if e.url and not e.contacts_json["email"])
    session = demo.post("/api/browser/sessions", json={"entity_id": entity.id}).json()
    detail = wait_for(demo, session["id"], "done")
    assert detail["entity"]["title"] == entity.title and detail["creator"] is None
    assert any(step["url"].endswith("/contact") for step in detail["steps"])
    email = demo.get(f"/api/entities/{entity.id}").json()["contacts"]["email"]
    assert email.endswith(".example") and email == detail["findings"]["emails"][0]
