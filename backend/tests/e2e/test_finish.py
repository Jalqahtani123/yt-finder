"""Going to pages with G, a shared brief, notes on a chart, keys in forms, access tokens, and the look on the first step."""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, expect

from e2e.conftest import PHONE, misfits, settled

CANVAS = "getComputedStyle(document.body).backgroundColor"
PAPER, GRAPHITE, FOREST = "rgb(246, 243, 236)", "rgb(20, 22, 26)", "rgb(17, 26, 22)"


def brief_of(page: Page) -> str:
    items = page.request.get("/api/promos").json()["items"]
    return next(item["share_token"] for item in items if item["drop_at"])


# G, then a letter ------------------------------------------------------------------------


def test_g_and_a_letter_go_to_every_page(visit):
    page = settled(visit("/settings/appearance"))
    pages = {"q": "/queue", "d": "/", "m": "/map", "b": "/browser", "o": "/outreach", "l": "/learning", "p": "/plugins",
             "i": "/integrations", "s": "/settings"}  # fmt: skip
    for key, path in pages.items():
        page.keyboard.press("g")
        page.keyboard.press(key)
        page.wait_for_url(re.compile(rf"^[^/]+//[^/]+{re.escape(path)}(\\?.*)?$"))
        settled(page)


def test_the_second_letter_is_not_a_command_of_the_page(visit):
    page = settled(visit("/queue"))
    page.keyboard.press("g")
    page.keyboard.press("s")  # alone it opens the choices for skipping
    page.wait_for_url("**/settings")
    page.go_back()
    settled(page)
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.keyboard.press("?")
    sheet = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(sheet.get_by_role("region", name="Go to")).to_contain_text("Learning Lab")
    page.keyboard.press("g")
    page.keyboard.press("m")
    expect(sheet).to_be_visible()
    assert page.url.endswith("/queue")


# A shared brief --------------------------------------------------------------------------


def test_a_shared_brief_is_paper_for_everyone(visit):
    token = brief_of(visit("/outreach?tab=promos"))
    page = visit(f"/b/{token}", signed_in=False, storage={"scoutos.theme": "forest"}, color_scheme="dark")
    page.get_by_role("heading", level=1).wait_for()
    assert page.evaluate(CANVAS) == PAPER
    page.get_by_role("button", name="Dark page").click()
    assert page.evaluate(CANVAS) == GRAPHITE
    page.reload()
    page.get_by_role("button", name="Light page").wait_for()
    assert page.evaluate(CANVAS) == GRAPHITE  # the choice stays
    assert page.evaluate("localStorage.getItem('scoutos.theme')") == "forest"  # and touches nothing else


def test_a_shared_brief_can_be_copied_and_ticked_off(visit):
    token = brief_of(visit("/outreach?tab=promos"))
    page = visit(
        f"/b/{token}", signed_in=False, permissions=["clipboard-read", "clipboard-write"], timezone_id="Europe/Madrid"
    )
    data = page.request.get(f"/api/briefs/{token}").json()
    page.get_by_role("button", name="Copy tracking link").click()
    expect(page.get_by_role("button", name="Copied")).to_be_visible()
    assert page.evaluate("navigator.clipboard.readText()") == data["tracking_url"]
    page.get_by_role("button", name="Copy description block").click()
    page.wait_for_timeout(200)
    assert page.evaluate("navigator.clipboard.readText()") == data["description_snippet"]
    facts = page.locator("dl").first
    expect(facts).to_contain_text("UTC")
    expect(facts).to_contain_text("Your time")

    sent = []
    page.on("request", lambda request: sent.append(request.url))
    boxes = page.get_by_role("checkbox")
    boxes.nth(1).check()
    expect(page.get_by_role("status").filter(has_text="1 of 4 done.")).to_be_visible()
    assert sent == []  # nobody else hears of it
    page.reload()
    expect(boxes.nth(1)).to_be_checked()
    expect(boxes.nth(0)).not_to_be_checked()
    width = page.evaluate("document.querySelector('[data-printable]').getBoundingClientRect().width")
    measure = page.evaluate("""() => { const probe = document.createElement('div'); probe.style.width = '68ch';
      document.querySelector('main').append(probe); const wide = probe.getBoundingClientRect().width; probe.remove(); return wide; }""")
    assert abs(width - measure) <= 1


def test_a_shared_brief_fits_a_phone(visit):
    token = brief_of(visit("/outreach?tab=promos"))
    page = visit(f"/b/{token}", PHONE, signed_in=False, has_touch=True)
    page.get_by_role("heading", level=1).wait_for()
    assert misfits(page) == []


# The Learning Lab ------------------------------------------------------------------------


def test_the_chart_tells_when_a_rule_came(visit):
    page = settled(visit("/learning"))
    mark = page.get_by_role("button", name=re.compile("Added “Skip channels.+caught since"))
    expect(mark.first).to_be_visible()
    words = mark.first.get_attribute("aria-label")
    mark.first.focus()
    note = page.locator("main .shadow-overlay")
    expect(note).to_contain_text(re.search("Added .+", words)[0][:40])
    page.keyboard.press("Escape")
    expect(note).to_have_count(0)
    expect(page.get_by_text("Early sample")).to_have_count(0)


def test_few_reviews_are_called_an_early_sample(visit):
    page = visit("about:blank")

    def few(route):
        answer = route.fetch()
        body = answer.json()
        body["trends"][-1] |= {"reviewed": 9}
        route.fulfill(response=answer, body=json.dumps(body))

    page.route("**/api/learning?*", few)
    page.goto("/learning")
    expect(page.get_by_text("Early sample — percentages swing until 10+ reviews.")).to_be_visible()


# Forms and tokens ------------------------------------------------------------------------


def test_a_key_can_be_looked_at_while_it_is_typed(visit):
    page = settled(visit("/plugins?open=web-domain-scout"))
    field = page.get_by_label("Brave Search API key", exact=True)
    field.fill("only-typed-here")
    expect(field).to_have_attribute("type", "password")
    page.get_by_role("button", name="Show Brave Search API key").click()
    expect(field).to_have_attribute("type", "text")
    page.get_by_role("button", name="Hide Brave Search API key").click()
    expect(field).to_have_attribute("type", "password")


@pytest.mark.parametrize("viewport", [None, PHONE])
def test_forms_of_plugins_line_up(visit, viewport):
    page = settled(visit("/plugins?run=map-places-scout", viewport, reduced_motion="reduce"))
    edges = page.evaluate(
        "[...document.querySelectorAll('#plugin-run :is(label, .control)')].map((n) => Math.round(n.getBoundingClientRect().left))"
    )
    assert len(edges) > 6 and len(set(edges)) == 1
    assert misfits(page) == []


def test_plugins_that_are_on_come_first_and_are_marked(visit):
    page = settled(visit("/plugins"))
    for group in page.locator("main section[aria-labelledby^=plugins-] ul.grid").all():
        on = [
            row.get_by_role("switch").get_attribute("aria-checked") == "true"
            for row in group.locator("> li:not([aria-hidden])").all()
        ]
        assert on == sorted(on, reverse=True)
        assert group.locator("[data-enabled]").count() == sum(on)


def test_an_access_token_is_shown_once(visit):
    page = settled(visit("/integrations", permissions=["clipboard-read", "clipboard-write"]))
    page.get_by_role("button", name="New access token").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("Name").fill("Test agent")
    dialog.get_by_role("button", name="New access token").click()
    expect(dialog).to_contain_text("Shown once — save it now")
    block = dialog.get_by_role("region", name="Bearer token")
    token = block.locator("code").inner_text()
    block.get_by_role("button", name="Copy").click()
    page.wait_for_timeout(200)
    assert page.evaluate("navigator.clipboard.readText()") == token
    page.keyboard.press("Escape")
    expect(page.locator("main")).to_contain_text("Test agent")
    assert token not in page.content()


def test_an_update_shows_how_far_it_is(visit):
    page = visit("about:blank")
    shown = {"state": "downloading", "percent": 42}

    def updating(route):
        answer = route.fetch()
        body = answer.json() | {"available": True, "method": "desktop", "can_install": True, "latest": "9.9.9"}
        body["progress"] = body["progress"] | shown
        route.fulfill(response=answer, body=json.dumps(body))

    page.route("**/api/updates", updating)
    page.goto("/settings/health")
    bar = page.get_by_role("progressbar")
    expect(bar).to_have_attribute("aria-valuenow", "42")
    shown |= {"state": "installing", "percent": None}
    expect(bar).to_have_attribute("aria-valuenow", "100")


# The first steps -------------------------------------------------------------------------


@pytest.mark.parametrize("viewport", [None, PHONE])
def test_the_look_can_be_chosen_on_the_first_step(visit, viewport):
    page = visit("/onboarding", viewport, storage={"scoutos.theme": "graphite"})
    bar = page.get_by_role("radiogroup", name="Theme")
    bar.get_by_role("radio", name="Forest").click()
    assert page.evaluate("localStorage.getItem('scoutos.theme')") == "forest"
    assert misfits(page) == []
    page.goto("/")
    settled(page)
    assert page.evaluate(CANVAS) == FOREST


def test_every_step_fits_a_phone(visit):
    """The last test of this file, because it leaves a new, empty workspace open."""
    page = visit("/onboarding", PHONE, has_touch=True)
    page.get_by_label("Product name").first.fill("Test thing")
    assert misfits(page) == []
    page.get_by_role("button", name=re.compile("Create|Continue|Next")).first.click()
    for heading in ("Connect an AI provider", "Connect YouTube", "Ready to scout"):
        expect(page.get_by_role("heading", level=1)).to_have_text(heading)
        page.locator("main .skeleton").first.wait_for(state="detached")
        assert misfits(page) == [], heading
        expect(page.get_by_role("radiogroup", name="Theme")).to_have_count(0)  # one step has it, the others stay short
        if heading != "Ready to scout":
            page.locator("main footer button").last.click()
