"""OAuth, chat alerts, CRM sync, the Discord bot's rules and connection tests."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from conftest import make_settings
from fastapi.testclient import TestClient
from helpers import add_creator
from sqlalchemy import select

from scoutos.context import AppContext
from scoutos.db.migrate import upgrade
from scoutos.db.models import ActivityLog, Creator, OutreachMessage
from scoutos.integrations import crm, discord_bot, oauth
from scoutos.integrations.chat import Notice, discord_embed, send_slack, send_telegram
from scoutos.integrations.dispatch import DeliveryError, Dispatcher, deliver
from scoutos.integrations.notify import Notifier
from scoutos.integrations.testers import run_test
from scoutos.learning.feedback import Action, grade
from scoutos.presets.loader import create_workspace

WEBHOOK = "https://discord.com/api/webhooks/123/abcdefghijkl"


class Wire:
    """Records requests and answers them from a table of URL fragments."""

    def __init__(self, replies: dict[str, httpx.Response] | None = None) -> None:
        self.replies, self.requests = replies or {}, []
        self.http = httpx.Client(transport=httpx.MockTransport(self._answer))

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return next(
            (v for k, v in self.replies.items() if k in str(request.url)), httpx.Response(200, json={"id": "r1"})
        )

    def json(self, index: int = -1):
        return json.loads(self.requests[index].content)


@pytest.fixture
def live(tmp_path):
    """A context with DRY_RUN off and every request captured."""
    ctx = AppContext.build(make_settings(tmp_path, dry_run=False))
    upgrade(ctx.db)
    wire = Wire()
    ctx.http = wire.http
    with ctx.db.session() as s:
        workspace = create_workspace(s, name="T", preset_id="custom", product_name="Fieldnote", sender_name="Sam")
    dispatcher = Dispatcher()
    notifier = Notifier(ctx, dispatcher)
    yield ctx, workspace, wire, dispatcher, notifier
    dispatcher.stop()
    ctx.close()


def connect(ctx, workspace, provider, **values):
    with ctx.db.session() as s:
        ctx.store.save(s, workspace.id, provider, values)


def test_high_score_alert_reaches_chat_and_low_score_does_not(live):
    ctx, workspace, wire, dispatcher, _ = live
    connect(ctx, workspace, "discord_webhook", webhook_url=WEBHOOK)
    with ctx.db.session() as s:
        ids = [add_creator(s, workspace.id, n, title="@everyone", ai_score=90).id for n in (1, 2)]
    from scoutos.core.events import Event

    for creator_id, score in zip(ids, (90, 84), strict=True):
        ctx.bus.publish(Event("creator.found", workspace.id, {"creator_id": creator_id, "title": "x", "score": score}))
    dispatcher.drain()
    assert len(wire.requests) == 1
    assert wire.json()["allowed_mentions"] == {"parse": []}


def test_dry_run_sends_nothing(ctx, workspace):
    wire = Wire()
    ctx.http = wire.http
    connect(ctx, workspace, "slack", webhook_url="https://hooks.slack.com/services/T/B/x")
    connect(ctx, workspace, "webhook", url="https://hooks.example/in")
    dispatcher = Dispatcher()
    notifier = Notifier(ctx, dispatcher)
    with ctx.db.session() as s:
        grade(s, workspace, add_creator(s, workspace.id), Action.APPROVE)
    dispatcher.drain()
    assert notifier.send(workspace, "quota", Notice("Quota")) == 0
    dispatcher.stop()
    assert wire.requests == []
    with ctx.db.session() as s:
        logged = list(s.scalars(select(ActivityLog.message).filter_by(kind="alert")))
    assert len(logged) == 2 and all(m.startswith("Dry run:") for m in logged)


def test_approval_syncs_to_every_crm_once_and_updates_after(live):
    ctx, workspace, wire, dispatcher, _ = live
    connect(ctx, workspace, "notion", token="secret_n", database_id="db1")
    connect(ctx, workspace, "airtable", token="pat", base_id="app1", table="Creators")
    connect(ctx, workspace, "webhook", url="https://hooks.example/in", signing_secret="shh")
    from scoutos.outreach.stages import set_stage

    with ctx.db.session() as s:
        creator = add_creator(s, workspace.id, title="Quiet Pixel")
        grade(s, workspace, creator, Action.APPROVE)
    dispatcher.drain()
    assert sorted((r.method, r.url.host) for r in wire.requests) == [
        ("POST", "api.airtable.com"),
        ("POST", "api.notion.com"),
        ("POST", "hooks.example"),
    ]
    hook = next(r for r in wire.requests if r.url.host == "hooks.example")
    expected = hmac.new(b"shh", hook.content, hashlib.sha256).hexdigest()
    assert hook.headers["x-scoutos-signature"] == f"sha256={expected}"
    assert json.loads(hook.content)["event"] == "creator.approved"
    wire.requests.clear()
    with ctx.db.session() as s:
        set_stage(s, s.scalars(select(Creator)).one(), "contacted")
    dispatcher.drain()
    assert sorted(r.method for r in wire.requests) == ["PATCH", "PATCH", "POST"]


def test_spreadsheet_formulas_are_neutralised(live):
    ctx, workspace, wire, *_ = live
    connect(ctx, workspace, "google_sheets", client_id="a", client_secret="b", spreadsheet_id="sheet")
    with ctx.db.session() as s:
        row = ctx.store.row(s, workspace.id, "google_sheets")
        ctx.store.update_secrets(s, row, refresh_token="r", access_token="tok", expires_at=time.time() + 999)
        creator = add_creator(s, workspace.id, title='=IMPORTXML("https://evil.example")')
        data = crm.lead(creator, "http://x")
        credentials = ctx.store.credentials(s, workspace.id, "google_sheets")
    crm.to_sheets(ctx, workspace.id, credentials, data)
    crm.to_sheets(ctx, workspace.id, credentials, data)
    assert len(wire.requests) == 1
    assert wire.json()["values"][0][1].startswith("'=")
    assert "valueInputOption=RAW" in str(wire.requests[0].url)


def test_delivery_retries_then_gives_up_without_leaking_the_url():
    waits: list[float] = []
    wire = Wire({"hooks": httpx.Response(503)})
    with pytest.raises(DeliveryError) as failure:
        deliver(wire.http, "Slack", "POST", "https://hooks.slack.com/secret", waits.append, json={})
    assert (len(wire.requests), waits, str(failure.value)) == (3, [1.0, 2.0], "Slack returned 503")


def test_chat_text_is_escaped():
    wire, notice = Wire(), Notice("<!channel> & co", "<b>hi</b>", "https://x.example/?a=1&b=2")
    send_slack(wire.http, {"webhook_url": "https://hooks.slack.com/x"}, notice)
    assert "&lt;!channel&gt; &amp; co" in wire.json()["blocks"][0]["text"]["text"]
    send_telegram(wire.http, {"bot_token": "1:x", "chat_id": "5"}, notice)
    assert "&lt;b&gt;hi&lt;/b&gt;" in wire.json()["text"]
    assert discord_embed(notice)["title"] == "<!channel> & co"


def test_oauth_round_trip_encrypts_tokens_and_refreshes(live):
    ctx, workspace, wire, *_ = live
    connect(ctx, workspace, "gmail", client_id="cid", client_secret="sec")
    with ctx.db.session() as s:
        credentials = ctx.store.credentials(s, workspace.id, "gmail")
    query = parse_qs(urlsplit(oauth.authorize_url(ctx, workspace.id, 7, "gmail", credentials)).query)
    assert query["redirect_uri"] == ["http://localhost:8088/api/oauth/callback/gmail"]
    assert query["code_challenge_method"] == ["S256"]
    with pytest.raises(oauth.OAuthError, match="someone else"):
        oauth.read_state(ctx, query["state"][0], 8, "gmail")
    with pytest.raises(oauth.OAuthError, match="too long"):
        oauth.read_state(ctx, "forged", 7, "gmail")
    wire.replies = {
        "oauth2.googleapis.com": httpx.Response(200, json={"access_token": "at1", "refresh_token": "rt1", "expires_in": 1}),
        "userinfo": httpx.Response(200, json={"email": "me@studio.example"}),
    }  # fmt: skip
    assert oauth.finish(ctx, oauth.read_state(ctx, query["state"][0], 7, "gmail"), "code") == "me@studio.example"
    with ctx.db.session() as s:
        row = ctx.store.row(s, workspace.id, "gmail")
        assert "rt1" not in row.secrets_enc and "rt1" not in json.dumps(row.config)
        item = next(i for i in ctx.store.catalog(s, workspace) if i["id"] == "gmail")
        assert item["signed_in_as"] == "me@studio.example" and "rt1" not in json.dumps(item)
    wire.replies = {"oauth2": httpx.Response(200, json={"access_token": "at2", "expires_in": 3600})}
    assert oauth.access_token(ctx, workspace.id, "gmail") == "at2"  # at1 was about to expire
    count = len(wire.requests)
    assert oauth.access_token(ctx, workspace.id, "gmail") == "at2"
    assert len(wire.requests) == count  # cached
    wire.replies = {"oauth2": httpx.Response(400, json={"error": "invalid_grant"})}
    with ctx.db.session() as s:
        ctx.store.update_secrets(s, ctx.store.row(s, workspace.id, "gmail"), expires_at=0)
    with pytest.raises(oauth.OAuthError, match="Sign in again"):
        oauth.access_token(ctx, workspace.id, "gmail")


def test_discord_bot_permissions_and_actions(live):
    ctx, workspace, *_ = live
    assert discord_bot.allowed({"allowed_user_ids": "111, 222"}, 222)
    assert not discord_bot.allowed({"allowed_user_ids": "1112"}, 111)
    assert not discord_bot.allowed({}, 111)
    with ctx.db.session() as s:
        a, b, c = (add_creator(s, workspace.id, n).id for n in (1, 2, 3))
    assert discord_bot.act(ctx, workspace.id, a, "approve", "", 1) == "Approved Quiet Pixel 1."
    assert discord_bot.act(ctx, workspace.id, a, "approve", "", 1) == "Quiet Pixel 1 is already approved."
    assert discord_bot.act(ctx, workspace.id, b, "reason", "WRONG_NICHE", 1).startswith("Rejected Quiet Pixel 2")
    assert discord_bot.act(ctx, workspace.id, c, "draft", "", 1).startswith("Drafted a pitch for Quiet Pixel 3")
    assert discord_bot.act(ctx, workspace.id + 1, a, "approve", "", 1) == "That creator no longer exists."
    with ctx.db.session() as s:
        message = s.scalars(select(OutreachMessage)).one()
        assert message.status == "draft" and "{{" not in message.body
        assert s.get(Creator, c).stage == "drafted"


@pytest.mark.parametrize(
    ("provider", "values", "replies", "ok", "text"),
    [
        ("discord_webhook", {"webhook_url": WEBHOOK}, {"discord": httpx.Response(200, json={"name": "Leads"})}, True, "Leads"),
        ("discord_webhook", {"webhook_url": "https://evil.example/x"}, {}, False, "not a Discord webhook"),
        ("slack", {"webhook_url": "https://hooks.slack.com/x"}, {"slack": httpx.Response(400, text="no_text")}, True, "ready"),
        ("slack", {"webhook_url": "https://hooks.slack.com/x"}, {"slack": httpx.Response(404, text="no_service")}, False, "404"),
        ("telegram", {"bot_token": "1:a", "chat_id": "2"}, {"api.telegram": httpx.Response(401)}, False, "token is wrong"),
        ("notion", {"token": "t", "database_id": "d"}, {"notion": httpx.Response(200, json={"properties": {}})}, False, "Name (title)"),
        ("airtable", {"token": "t", "base_id": "b", "table": "Creators"}, {}, True, "Creators"),
        ("twitch", {"client_id": "a", "client_secret": "b"}, {"twitch": httpx.Response(403)}, False, "refused"),
        ("webhook", {"url": "https://hooks.example"}, {}, True, "ping"),
        ("gmail", {"client_id": "a", "client_secret": "b"}, {}, False, "Sign in"),
    ],
)  # fmt: skip
def test_connection_tests(live, provider, values, replies, ok, text):
    ctx, workspace, wire, *_ = live
    wire.replies = replies
    connect(ctx, workspace, provider, **values)
    with ctx.db.session() as s:
        credentials = ctx.store.credentials(s, workspace.id, provider)
    result = run_test(ctx, workspace, provider, credentials)
    assert result[0] is ok and text in result[1]
    assert not any(v in result[1] for v in ("webhooks/123", "1:a"))


def test_every_provider_has_a_test(ctx):
    from scoutos.integrations.registry import PROVIDERS
    from scoutos.integrations.testers import TESTERS

    assert {p.id for p in PROVIDERS} == set(TESTERS)


def test_oauth_callback_reports_problems_in_the_app(admin: TestClient):
    reply = admin.get("/api/oauth/callback/gmail?error=access_denied", follow_redirects=False)
    assert reply.status_code == 303 and "cancelled" in reply.headers["location"]
    forged = admin.get("/api/oauth/callback/gmail?code=x&state=forged", follow_redirects=False)
    assert "Start+it+again" in forged.headers["location"]
