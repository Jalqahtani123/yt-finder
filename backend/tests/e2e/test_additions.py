"""Saved views, snoozing, limits, paper, tags, split panes, the audit log, and what a view-only account sees."""

from __future__ import annotations

import json
import re
from datetime import timedelta

import pytest
from conftest import PASSWORD
from playwright.sync_api import Page, Route, expect

from e2e.conftest import DESKTOP, PHONE, misfits, settled
from scoutos.core.clock import utcnow


def toast(page: Page, text: str | re.Pattern[str]):
    return page.locator("[data-toast]").filter(has_text=text)


def rail(page: Page):
    return page.locator("main ul button[aria-current]")


def changed(route: Route, edit) -> None:
    """The server's own answer with a few values changed."""
    answer = route.fetch()
    body = answer.json()
    edit(body)
    route.fulfill(response=answer, body=json.dumps(body))


# Saved views -----------------------------------------------------------------------------


def test_a_view_is_saved_found_and_brought_back(visit):
    page = settled(visit("/queue?type=place&min_score=60"))
    page.get_by_role("button", name="Save this view").click()
    page.get_by_role("textbox", name="Name of the view").fill("Good places")
    page.keyboard.press("Enter")
    views = page.get_by_role("group", name="Saved views")
    pill = views.get_by_role("button", name="Good places", exact=True)
    expect(pill).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("button", name="Save this view")).to_have_count(0)  # it is saved already

    page.goto("/learning")
    settled(page)
    page.keyboard.press("Control+k")
    page.keyboard.type("good places")
    expect(page.get_by_role("option", name="Good places")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Enter")
    page.wait_for_url("**/queue?type=place&min_score=60")

    views.get_by_role("button", name="Remove the view Good places").click()
    expect(pill).to_have_count(0)
    toast(page, "Removed the view").get_by_role("button", name="Undo").click()
    expect(pill).to_be_visible()


def test_views_fit_on_a_phone(visit):
    page = settled(visit("/queue?min_score=60&tab=approved", PHONE, has_touch=True, reduced_motion="reduce"))
    page.get_by_role("button", name="Save this view").tap()
    page.get_by_role("textbox", name="Name of the view").fill("A name that is nearly forty characters")
    assert misfits(page) == []
    page.get_by_role("button", name="Save view", exact=True).tap()
    expect(toast(page, "Saved the view")).to_be_visible()
    assert misfits(page) == []


# Snoozing --------------------------------------------------------------------------------


def test_snoozing_from_the_keyboard_and_back(visit):
    page = settled(visit("/queue"))
    count = rail(page).count()
    name = page.locator("article h2").inner_text()
    page.keyboard.press("s")
    menu = page.get_by_role("dialog", name="Skip or snooze")
    expect(menu.get_by_role("button")).to_have_text(["Tomorrow 10 AM", "In 3 days", "Next Monday", "Skip for good"])
    page.keyboard.press("Enter")  # the first choice has the focus
    expect(toast(page, f"Snoozed {name} until")).to_contain_text("10:00")
    expect(rail(page)).to_have_count(count - 1)
    page.get_by_role("button", name="Snoozed 1").click()
    expect(page.get_by_role("tab", selected=True)).to_contain_text("Snoozed")
    expect(page.locator("article h2")).to_have_text(name)
    page.get_by_role("button", name="Bring back now").click()
    expect(page.locator("article")).to_have_count(0)
    page.get_by_role("tab", name="To review").click()
    expect(rail(page)).to_have_count(count)

    page.keyboard.press("s")
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    toast(page, "Snoozed").last.get_by_role("button", name="Undo").click()
    expect(rail(page)).to_have_count(count)


def test_a_queue_that_is_all_snoozed_says_so(visit):
    page = visit("about:blank")
    empty = {"items": [], "total": 0, "counts": {"pending": 0, "snoozed": 3}}
    page.route(re.compile(r"/api/creators\?"), lambda route: route.fulfill(json=empty))
    page.goto("/queue")
    expect(page.get_by_text("Everything waiting is snoozed")).to_be_visible()
    page.get_by_role("button", name="Show snoozed").click()
    page.wait_for_url("**/queue?tab=snoozed")


def test_snoozing_on_a_phone_is_a_sheet(visit):
    page = settled(visit("/queue", PHONE, has_touch=True))
    page.get_by_role("button", name="Skip", exact=True).tap()
    sheet = page.get_by_role("dialog", name="Skip or snooze")
    expect(sheet.get_by_role("button", name="Next Monday")).to_be_visible()
    assert misfits(page) == []


# Limits and services that fail -----------------------------------------------------------


def test_a_full_limit_says_what_still_works(visit):
    page = visit("about:blank")

    def full(body):
        body["quota"]["search"] |= {"used": 100, "exhausted": True}
        body["youtube_problem"] = "refused"

    page.route("**/api/dashboard?*", lambda route: changed(route, full))
    page.goto("/")
    notice = page.locator("[data-trouble=quota]")
    expect(notice).to_contain_text("Today's YouTube search limit is full (100 of 100). Resets at midnight PT.")
    expect(notice).to_contain_text("still be reviewed")
    expect(notice).to_contain_text("Paused searches until midnight PT so we don't hit Google's limit.")
    clock = notice.get_by_role("timer")
    expect(clock).to_have_text(re.compile(r"^(\d+:)?\d+:\d\d$"))
    first = clock.inner_text()
    expect(clock).not_to_have_text(first)
    expect(page.locator("[data-trouble=refused]").get_by_role("link")).to_have_attribute("href", re.compile("youtube"))


def test_the_limits_are_told_on_the_plugins_page(visit):
    page = settled(visit("/plugins"))
    page.get_by_role("button", name="Limits").click()
    panel = page.get_by_role("dialog", name="Limits")
    expect(panel.get_by_role("meter", name="Searches")).to_have_attribute("aria-valuemax", "100")
    expect(panel.get_by_role("meter", name="General units")).to_have_attribute("aria-valuemax", "10000")
    expect(panel).to_contain_text("1 request/sec · Cached results reused · OpenStreetMap terms")


def test_a_busy_map_server_can_be_asked_again_after_a_break(visit):
    page = visit("about:blank")
    run = {"id": 1, "plugin_id": "map-places-scout", "trigger": "manual", "input": {"location": "Porto"}, "goal": "cafe",
           "status": "failed", "message": "The map server is busy", "problem": "busy", "found": 0, "queued": 0, "filtered": 0,
           "duplicates": 0, "area": None, "created_at": utcnow().isoformat()}  # fmt: skip
    ended = {"ended_at": (utcnow() - timedelta(seconds=118)).isoformat()}
    page.route("**/api/plugins/runs*", lambda route: route.fulfill(json=[run | ended]))
    asked = []
    page.route(
        "**/map-places-scout/run",
        lambda route: (asked.append(route.request.post_data_json), route.fulfill(json={"id": 2})),
    )
    page.goto("/plugins")
    notice = page.locator("[data-trouble=busy]")
    again = notice.get_by_role("button", name="Try again")
    expect(again).to_be_disabled()
    expect(again).to_be_enabled(timeout=6000)
    expect(notice.get_by_role("timer")).to_have_count(0)
    with page.expect_response("**/map-places-scout/run"):
        again.click()
    assert asked[0]["values"] == {"location": "Porto"}


def test_a_missing_browser_and_a_silent_server_say_what_to_do(visit, site):
    page = visit("/browser")
    lead = page.request.get("/api/creators?status=approved").json()["items"][0]
    headers = {"Origin": site.url}
    row = page.request.post("/api/browser/sessions", data={"creator_id": lead["id"], "force": True}, headers=headers).json()  # fmt: skip
    page.request.post(f"/api/browser/sessions/{row['id']}/stop", headers=headers)
    page.route(f"**/api/browser/sessions/{row['id']}", lambda route: changed(route, lambda b: b.update(status="failed", problem="no_browser")))  # fmt: skip
    page.route("**/api/browser/sessions", lambda route: changed(route, lambda b: b["sessions"][0].update(status="failed")))  # fmt: skip
    page.goto(f"/browser?session={row['id']}")
    expect(page.locator("[data-trouble=noBrowser]")).to_contain_text("playwright install chromium")

    server = {"id": 9, "name": "Wiki", "url": "http://wiki.test/mcp", "enabled": True, "status": "error", "status_message": "Wiki: it could not be reached",
              "tools": [], "allowed_tools": [], "token": "", "header": ""}  # fmt: skip
    page.route("**/api/mcp", lambda route: changed(route, lambda b: b.update(servers=[server])))
    page.goto("/integrations")
    notice = page.locator("[data-trouble=mcp]")
    expect(notice).to_contain_text("ScoutOS cannot reach Wiki.")
    expect(notice).to_contain_text("Everything else works.")
    expect(notice.get_by_role("button", name="Check again")).to_be_enabled()


# A brief on paper ------------------------------------------------------------------------


def on_paper(page: Page) -> dict:
    return page.evaluate("""() => { const shown = (node) => node.getClientRects().length > 0; const brief = document.querySelector('[data-printable]');
      return { paper: getComputedStyle(document.documentElement).backgroundColor, ink: getComputedStyle(brief.querySelector('h1')).color, buttons: [...document.querySelectorAll('button, nav, aside, [download]')].filter(shown).length,
        title: shown(brief.querySelector('h1')), text: brief.innerText }; }""")


@pytest.mark.parametrize("theme", ["midnight-ink", "paper"])
def test_a_brief_prints_black_on_white_without_the_app(visit, site, theme):
    page = settled(visit("/outreach?tab=promos", storage={"scoutos.theme": theme}))
    token = page.request.get("/api/promos").json()["items"][0]["share_token"]
    page.get_by_role("button", name="Brief").first.click()
    expect(page.locator("[data-printable] section").first).to_be_visible()
    page.emulate_media(media="print")
    inside = on_paper(page)
    page.emulate_media(media="screen")
    page.goto(f"/b/{token}")
    page.locator("[data-printable] h1").wait_for()
    page.emulate_media(media="print")
    for sheet in (inside, on_paper(page)):
        assert sheet["paper"] == "rgb(255, 255, 255)" and sheet["ink"] == "rgb(0, 0, 0)"
        assert sheet["title"] and sheet["buttons"] == 0
        assert re.search(r"Goes live\s+(To be agreed|.+\sUTC\b)", sheet["text"])
    sheet = page.pdf(format="A4")
    assert sheet.startswith(b"%PDF") and sheet.count(b"/Type /Page\n") == 1  # one page to hand over


# Tags ------------------------------------------------------------------------------------


def test_a_tag_is_made_in_the_drawer_and_taken_off_again(visit):
    page = settled(visit("/queue"))
    page.keyboard.press("d")
    drawer = page.get_by_role("dialog", name=re.compile("Details for"))
    drawer.get_by_role("button", name="Add tag").click()
    page.get_by_role("textbox", name="Find or create a tag").fill("Lisbon trip")
    page.get_by_role("radiogroup", name="Look of the tag").get_by_role("radio", name="Good").click()
    page.get_by_role("button", name="Create “Lisbon trip”").click()
    tags = drawer.get_by_role("list", name="Tags")
    off = tags.get_by_role("button", name="Remove tag Lisbon trip")
    expect(off).to_be_visible()
    assert page.request.get("/api/tags").json()["tags"][0]["tone"] == "positive"
    off.click()
    expect(off).to_have_count(0)
    toast(page, "removed").get_by_role("button", name="Undo").click()
    expect(off).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("article header")).to_contain_text("Lisbon trip")


# Split panes -----------------------------------------------------------------------------


@pytest.mark.parametrize(("path", "pane"), [("/queue", "main article"), ("/map", "[data-part=pins]")])
def test_the_line_between_two_panes_moves_and_stays(visit, path, pane):
    page = settled(visit(path))
    line = page.get_by_role("separator")
    usual = int(line.get_attribute("aria-valuenow"))
    before = page.locator(pane).bounding_box()
    line.focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Shift+ArrowRight")
    expect(line).to_have_attribute("aria-valuenow", str(usual + 64))
    after = page.locator(pane).bounding_box()
    moved = after["x"] - before["x"] if path == "/queue" else after["width"] - before["width"]
    assert abs(moved - 64) <= 1
    page.wait_for_timeout(400)
    page.reload()
    expect(line).to_have_attribute("aria-valuenow", str(usual + 64))

    box = line.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + 60)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2 - 40, box["y"] + 90, steps=4)
    page.mouse.up()
    expect(line).to_have_attribute("aria-valuenow", str(usual + 24))
    line.dblclick(position={"x": 4, "y": 60})
    expect(line).to_have_attribute("aria-valuenow", str(usual))
    page.keyboard.press("End")
    assert misfits(page) == []


# The audit log and the digest ------------------------------------------------------------


@pytest.mark.parametrize("viewport", [DESKTOP, PHONE])
def test_the_audit_log_reads_like_sentences(visit, viewport):
    page = visit("/settings/audit", viewport)
    settled(page)
    headers = {"Origin": page.url.split("/settings")[0]}
    lead = page.request.get("/api/creators?status=pending").json()["items"][0]
    page.request.post(f"/api/creators/{lead['id']}/feedback", data={"action": "approve"}, headers=headers)
    page.request.post(f"/api/creators/{lead['id']}/undo", headers=headers)
    page.reload()
    main = page.locator("main")
    expect(main).to_contain_text(f"Approved “{lead['title']}”")
    expect(main).to_contain_text("Status:")
    entry = main.locator("ins", has_text="approved").first
    expect(entry).to_be_visible()
    shown = page.evaluate("[...document.querySelectorAll('main :is(tr, li)')].map((n) => n.innerText).join(' ')")
    assert "{" not in re.sub(r"Raw details[\s\S]*?(?=Raw details|$)", "", shown)
    main.get_by_role("button", name="Raw details").first.click()
    expect(main.get_by_text("entity_type").first).to_be_visible()
    assert misfits(page) == []


def test_the_digest_is_copied_and_downloaded(visit):
    page = settled(visit("/?days=7", permissions=["clipboard-read", "clipboard-write"]))
    page.get_by_role("button", name="Copy weekly summary").click()
    expect(toast(page, "Copied")).to_be_visible()
    text = page.evaluate("navigator.clipboard.readText()")
    assert text.startswith("# ") and "reviewed: " in text
    with page.expect_download() as download:
        page.get_by_role("link", name="Download digest (.md)").click()
    assert re.fullmatch(r"scoutos-digest-\d{4}-\d\d-\d\d\.md", download.value.suggested_filename)


# Dry run and view-only -------------------------------------------------------------------


def test_the_dry_run_is_explained_where_it_matters(visit):
    page = visit("/outreach")
    for path in ("/outreach", "/browser", "/settings/features"):
        page.goto(path)
        expect(page.locator("[data-dryrun]")).to_contain_text("form Submit clicks are paused")


def test_a_view_only_account_sees_switched_off_buttons(visit, site):
    owner = visit("/settings/team")
    origin = {"Origin": site.url}
    body = {"username": "watcher", "password": PASSWORD, "role": "READ_ONLY"}
    assert owner.request.post("/api/auth/users", data=body, headers=origin).ok
    page = visit("/login", signed_in=False, allow=("401",))
    assert page.request.post("/api/auth/login", data={"username": "watcher", "password": PASSWORD}, headers=origin).ok
    sent = []
    page.on("request", lambda r: r.method != "GET" and sent.append(r.url))
    page.goto("/queue")
    settled(page)
    for name in ("Approve", "Reject", "Skip"):
        button = page.locator("article").get_by_role("button", name=name).first
        expect(button).to_have_attribute("aria-disabled", "true")
        expect(button).to_have_attribute("title", "View-only account")
    page.locator("article").get_by_role("button", name="Approve").click(force=True)
    expect(toast(page, "View-only account")).to_be_visible()
    page.keyboard.press("a")
    page.keyboard.press("s")
    for path in ("/", "/map", "/plugins", "/outreach?tab=templates", "/outreach?tab=promos", "/learning", "/browser"):
        page.goto(path)
        settled(page)
        expect(page.locator("main [aria-disabled=true]").first).to_have_attribute("title", re.compile("View-only"))
    assert sent == []


# The live browser ------------------------------------------------------------------------


def test_the_question_box_is_right_under_the_page_on_a_phone(visit):
    page = settled(visit("/browser", PHONE, has_touch=True))
    lead = page.request.get("/api/creators?status=approved").json()["items"][0]
    headers = {"Origin": page.url.split("/browser")[0]}
    started = page.request.post("/api/browser/sessions", data={"creator_id": lead["id"], "keep_open": True, "force": True}, headers=headers)  # fmt: skip
    assert started.ok, started.text()
    page.goto(f"/browser?session={started.json()['id']}")
    page.locator("#ask-ai").wait_for()
    view, field = page.locator("[data-page]").bounding_box(), page.locator("#ask-ai").bounding_box()
    assert 0 < field["y"] - (view["y"] + view["height"]) < 60
    assert misfits(page) == []
    page.request.post(f"/api/browser/sessions/{started.json()['id']}/stop", headers=headers)
