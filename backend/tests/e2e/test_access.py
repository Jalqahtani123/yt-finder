"""Usable by everyone, and still usable when something goes wrong: WCAG 2.2 AA, the keyboard, crashes and outages."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
from conftest import PASSWORD
from playwright.sync_api import Page, expect

import scoutos
from e2e.conftest import PHONE, ROUTES, settled, until

AXE = Path(scoutos.__file__).parents[2] / "frontend/node_modules/axe-core/axe.min.js"
# A checkbox in a label is as large as its label, which axe does not see. The map itself belongs to Leaflet.
RUN = """async () => (await axe.run(document, {
  exclude: [['.leaflet-container']], runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'],
})).violations.flatMap(({ id, nodes }) => nodes.filter((node) => {
  const label = id === 'target-size' && document.querySelector(node.target[0])?.closest('label')?.getBoundingClientRect();
  return !(label && label.width >= 24 && label.height >= 24);
}).map((node) => `${id}: ${node.html.slice(0, 160)}`))"""


@pytest.fixture(scope="session")
def axe() -> str:
    if not AXE.is_file():
        reason = "axe-core is not installed: run `npm ci` in frontend"
        pytest.fail(reason) if os.environ.get("SCOUTOS_E2E") == "required" else pytest.skip(reason)
    return AXE.read_text("utf-8")


def problems(page: Page, axe: str) -> list[str]:
    page.wait_for_timeout(250)
    page.evaluate(axe)
    return page.evaluate(RUN)


def moved_to(page: Page, path: str) -> Page:
    page.goto(path)
    return settled(page)


# WCAG 2.2 AA -----------------------------------------------------------------------------


@pytest.mark.parametrize("theme", ["graphite", "paper"], ids=["desktop-graphite", "phone-paper"])
def test_every_page_meets_wcag(visit, axe, theme):
    """Also without motion, and without a single error in the console, which `visit` checks."""
    size = {"viewport": PHONE, "has_touch": True} if theme == "paper" else {}
    page = visit("/", storage={"scoutos.theme": theme}, reduced_motion="reduce", **size)
    found = {path: wrong for path in ROUTES if (wrong := problems(moved_to(page, path), axe))}
    assert found == {}


@pytest.mark.parametrize("theme", ["forest", "midnight-ink"])
def test_the_other_themes_too(visit, axe, theme):
    page = visit("/", storage={"scoutos.theme": theme}, reduced_motion="reduce")
    paths = (
        "/",
        "/queue",
        "/queue?tab=rejected",
        "/outreach?layout=table",
        "/learning",
        "/plugins",
        "/settings/health",
    )
    found = {path: wrong for path in paths if (wrong := problems(moved_to(page, path), axe))}
    assert found == {}


def test_what_opens_over_a_page_meets_wcag(visit, axe):
    page = visit("/queue", reduced_motion="reduce")
    found = {}

    def look(name: str, path: str, *names: str | re.Pattern) -> None:
        moved_to(page, path)
        for label in names:
            page.get_by_role("button", name=label).first.click()
        expect(page.locator("dialog[open]").last).to_be_visible()
        if wrong := problems(page, axe):
            found[name] = wrong

    look("details", "/queue", re.compile("^Details for"))
    look("reject", "/queue", re.compile("^Reject"))
    look("keys", "/queue", "Keyboard shortcuts")
    look("palette", "/", re.compile("^Command palette"))
    look("export", "/outreach?layout=table", "Export")
    look("conversation", "/outreach?layout=table", "Copper Demos")
    look("duplicate", "/queue", "1 possible duplicate", "Compare")
    look("plugin", "/plugins?open=web-domain-scout")
    look("run", "/plugins?run=map-places-scout")
    assert found == {}


@pytest.mark.parametrize("viewport", [None, PHONE], ids=["desktop", "phone"])
def test_the_first_steps_meet_wcag(visit, axe, viewport):
    page = visit("/onboarding", viewport=viewport)
    page.locator("h1").first.wait_for()
    assert problems(page, axe) == []


def test_a_shared_brief_meets_wcag_on_both_pages(visit, axe):
    token = visit("/").request.get("/api/promos").json()["items"][0]["share_token"]
    page = visit(f"/b/{token}", signed_in=False)
    page.locator("h1").first.wait_for()
    assert problems(page, axe) == []
    page.get_by_role("button", name="Dark page").click()
    assert problems(page, axe) == []


def test_signing_in_meets_wcag_and_takes_a_pasted_password(visit, axe):
    page = visit("/login", signed_in=False, allow=("401",))
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    password = page.get_by_label("Password", exact=True)
    expect(password).to_be_visible()
    assert problems(page, axe) == []
    page.set_viewport_size(PHONE)
    assert problems(page, axe) == []
    page.get_by_label("Username").fill("owner")
    page.evaluate("(text) => navigator.clipboard.writeText(text)", PASSWORD)
    password.click()
    page.keyboard.press("Control+v")
    expect(password).to_have_value(PASSWORD)  # a password manager or a paste does all the remembering
    page.keyboard.press("Enter")
    expect(page.locator("main h1")).to_be_visible()


# The keyboard ----------------------------------------------------------------------------

# What has the focus, if no part of it can be seen or nothing marks it.
HIDDEN = """() => {
  const node = document.activeElement;
  if (!node || node === document.body) return '';
  const name = (node.getAttribute('aria-label') || node.textContent).trim().slice(0, 40), box = node.getBoundingClientRect();
  const points = [[0.5, 0.5], [0.1, 0.5], [0.9, 0.5], [0.5, 0.15], [0.5, 0.85]];
  const seen = points.some(([x, y]) => { const hit = document.elementFromPoint(box.x + box.width * x, box.y + box.height * y); return hit && (node.contains(hit) || hit.contains(node) && hit.tagName === 'LABEL'); });
  const style = getComputedStyle(node), marked = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) >= 2;
  return seen && marked ? '' : `${name || node.tagName}: ${seen ? 'no ring' : 'hidden'}`;
}"""


@pytest.mark.parametrize("path", ["/queue", "/outreach?layout=table", "/learning", "/settings/health"])
@pytest.mark.parametrize("viewport", [None, PHONE], ids=["desktop", "phone"])
def test_the_focus_is_always_in_sight(visit, path, viewport):
    page = settled(visit(path, viewport=viewport, reduced_motion="reduce"))
    if path.startswith("/outreach") and not viewport:
        page.locator("main tbody input[type=checkbox]").first.click()  # so that the bar floats above the page
        expect(page.get_by_role("region", name="Selection")).to_be_visible()
        page.evaluate("document.activeElement.blur(); scrollTo(0, 0)")
    lost = []
    for _ in range(70):
        page.keyboard.press("Tab")
        if wrong := page.evaluate(HIDDEN):
            lost.append(wrong)
    assert lost == []


def test_the_menu_can_be_skipped_and_help_stays_in_place(visit):
    page = settled(visit("/"))
    page.keyboard.press("Tab")
    skip = page.get_by_role("link", name="Skip to main content")
    expect(skip).to_be_focused()
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "main"
    places = set()
    for path in ("/", "/queue", "/map", "/outreach", "/settings/health"):
        moved_to(page, path)
        box = page.get_by_role("button", name="Keyboard shortcuts").bounding_box()
        places.add((round(box["x"]), round(box["y"])))
    assert len(places) == 1


# Crashes ---------------------------------------------------------------------------------


def test_a_page_that_crashes_leaves_the_rest_usable(visit):
    page = settled(visit("/", allow=("TypeError", "undefined", "Error")))
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.route("**/api/learning*", lambda route: route.fulfill(json={"token": "abc"}))
    menu = page.locator("aside")
    menu.get_by_role("link", name="Learning Lab").click()
    card = page.locator("main").get_by_role("alert")
    expect(card).to_contain_text("Something tripped up in this view.")
    card.get_by_role("button", name="Copy diagnostic details").click()
    report = page.evaluate("navigator.clipboard.readText()")
    for part in ("Time: 20", "Route: /learning", f"Version: {scoutos.__version__}", "Theme: ", "TypeError"):
        assert part in report
    cookie = page.context.cookies()[0]["value"]
    assert cookie not in report and "@" not in report.split("Browser:")[0]

    menu.get_by_role("link", name="Review queue").click()  # the menu still works, and the next page is fine
    expect(page.get_by_role("heading", name="Review queue")).to_be_visible()
    page.unroute("**/api/learning*")
    menu.get_by_role("link", name="Learning Lab").click()
    expect(page.get_by_role("heading", name="Learning Lab")).to_be_visible()


def test_a_view_can_be_loaded_again(visit):
    page = visit("/", allow=("TypeError", "undefined", "Error"))
    page.route("**/api/learning*", lambda route: route.fulfill(json={}), times=1)
    page.goto("/learning")
    page.get_by_role("button", name="Reload this view").click()
    expect(page.get_by_role("heading", name="Learning Lab")).to_be_visible()


def test_a_tab_from_before_an_update_offers_the_new_version(visit):
    page = settled(visit("/", allow=("404", "dynamically imported", "ERR_"), service_workers="block"))
    page.route("**/assets/Map-*.js", lambda route: route.fulfill(status=404))
    page.locator("aside").get_by_role("link", name="Map").click()
    card = page.locator("main").get_by_role("alert")
    expect(card).to_contain_text("ScoutOS was updated in the meantime.")
    page.unroute("**/assets/Map-*.js")
    card.get_by_role("button", name="Load latest version").click()
    expect(page.locator(".leaflet-container")).to_be_visible()


def test_a_crash_of_everything_still_says_what_to_do(visit):
    page = settled(visit("/", allow=("TypeError", "is not", "Error")))
    page.route("**/api/workspaces", lambda route: route.fulfill(json={"not": "a list"}))
    page.reload()
    expect(page.get_by_role("alert")).to_contain_text("ScoutOS could not open.")
    page.unroute("**/api/workspaces")
    page.get_by_role("button", name="Reload this view").click()
    expect(page.get_by_role("heading", name="Command center")).to_be_visible()


# Outages ---------------------------------------------------------------------------------


def test_an_outage_keeps_what_was_loaded_and_ends_by_itself(visit):
    page = settled(visit("/queue", allow=("ERR_INTERNET_DISCONNECTED", "Failed to load", "dynamically imported")))
    lead = page.locator("main ul button[aria-current=true] .font-medium").inner_text()
    banner = page.get_by_text("You're offline — showing the last saved view.")
    page.context.set_offline(True)
    expect(banner).to_be_visible()
    expect(page.locator("article, [data-part=score]").first).to_be_visible()
    assert page.locator("main ul button[aria-current=true] .font-medium").inner_text() == lead
    page.get_by_role("button", name="Retry now").click()
    expect(page.get_by_role("button", name="Retry now")).to_be_enabled()
    expect(banner).to_be_visible()  # it is honest about still being away
    page.locator("aside").get_by_role("link", name="Plugins").click()
    expect(page.locator("main")).to_contain_text("Can't reach ScoutOS right now")
    with page.expect_response(re.compile("/api/")):
        page.context.set_offline(False)
    expect(banner).to_be_hidden()


def test_no_internet_is_no_outage_for_a_server_at_home(visit):
    page = settled(visit("/queue"))
    until(page, "!!document.querySelector('aside .bg-positive')")
    page.evaluate("dispatchEvent(new Event('offline'))")  # as the browser says when only the way out is gone
    page.wait_for_timeout(800)
    expect(page.get_by_text("You're offline")).to_have_count(0)
