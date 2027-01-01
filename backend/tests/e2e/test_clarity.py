"""Scores, both sides of a decision, the funnel, filters, history, the map with its list, rules and link checks."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from e2e.conftest import PHONE, misfits, settled, until

TABLET = {"width": 768, "height": 1024}


def leads(page: Page):
    return page.locator("main ul button[aria-current]")


# A lead ----------------------------------------------------------------------------------


def test_a_creator_shows_its_score_once_with_both_sides(visit):
    page = settled(visit("/queue"))
    score = page.locator("[data-part=score]")
    expect(score.get_by_role("listitem").first).to_contain_text("Niche match")
    shown = [int(text.replace("−", "-")) for text in score.locator("li .tnum").all_inner_texts()]
    headline = int(score.locator("p.tnum").first.inner_text())
    assert sum(shown) == headline
    debate = page.locator("[data-part=debate]")
    expect(debate).to_contain_text("Why it fits")
    expect(debate).to_contain_text("Watch out for")
    expect(debate).to_contain_text("per 1,000 views")
    expect(debate.locator("[inert]")).to_contain_text("Measured")  # folded away, also for the keyboard
    debate.get_by_role("button", name="Show source evidence").click()
    expect(debate.locator("[inert]")).to_have_count(0)
    expect(debate).to_contain_text("Said on camera")
    sides = debate.locator("> div").first.locator("> div")
    assert sides.nth(0).bounding_box()["y"] == sides.nth(1).bounding_box()["y"]  # side by side


def test_a_place_says_nothing_about_video_prices(visit):
    page = settled(visit("/queue?type=place"))
    score = page.locator("[data-part=score]")
    for label in ("Category match", "Location relevance", "Contact completeness", "Details & hours"):
        expect(score).to_contain_text(label)
    expect(score).to_contain_text("Scored by workspace rules")
    text = page.locator("article").inner_text()
    assert "1,000 views" not in text and "CPM" not in text and "Shorts" not in text


def test_the_sides_stack_on_a_phone_and_the_drawer_fits(visit):
    page = settled(visit("/queue", viewport=PHONE, has_touch=True))
    sides = page.locator("[data-part=debate] > div").first.locator("> div")
    assert sides.nth(0).bounding_box()["y"] < sides.nth(1).bounding_box()["y"]
    page.get_by_role("button", name=re.compile("^Details for")).first.click()
    drawer = page.get_by_role("dialog", name=re.compile("^Details for"))
    expect(drawer.locator("[data-part=timeline] li").first).to_be_visible()
    assert misfits(page) == []


def test_history_can_be_filtered_and_turned_around(visit):
    page = settled(visit("/queue?tab=approved"))
    opener = page.get_by_role("button", name=re.compile("^Details for"))
    leads(page).nth(1).click()
    opener.click()
    drawer = page.get_by_role("dialog", name=re.compile("^Details for"))
    line = drawer.locator("[data-part=timeline]")
    expect(line.get_by_role("listitem").last).to_contain_text("Found")
    expect(line.locator("time").first).to_have_attribute("title", re.compile(r"^\d{4}-\d\d-\d\dT"))
    line.get_by_role("button", name="Newest first").click()
    expect(line.get_by_role("listitem").first).to_contain_text("Found")
    line.get_by_role("button", name="Decisions").click()
    expect(line.get_by_role("listitem")).to_have_count(1)
    expect(line.get_by_role("listitem")).to_contain_text("Approved")
    line.get_by_role("button", name="Notes").click()
    expect(line).to_contain_text("Nothing of this kind yet.")
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()
    expect(opener).to_be_focused()


# The funnel and filters ------------------------------------------------------------------


@pytest.mark.parametrize("viewport", [None, PHONE], ids=["desktop", "phone"])
def test_each_stage_opens_the_list_behind_its_number(visit, viewport):
    page = settled(visit("/", viewport=viewport))
    strip = page.get_by_role("navigation", name="Pipeline stages")
    expect(strip.get_by_role("button")).to_have_count(6)
    assert misfits(page) == []
    goals = {
        "Found": "/queue?tab=all", "Screened": "/queue?tab=screened", "Needs review": "/queue?tab=pending",
        "Approved": "/queue?tab=approved", "Contacted": "/outreach?stage=contacted", "Replied": "/outreach?stage=replied",
    }  # fmt: skip
    for name, goal in goals.items():
        page.goto("/")
        button = strip.get_by_role("button", name=re.compile(f"^{name}"))
        button.scroll_into_view_if_needed()
        number = button.locator("span").nth(1)
        expect(number).to_have_css("font-variant-numeric", re.compile("tabular-nums"))
        count = number.inner_text()
        button.click()
        expect(page).to_have_url(goal)
        settled(page)
        if goal.startswith("/queue"):
            expect(page.get_by_role("tab", selected=True)).to_contain_text(count)
        else:
            # Rows where there is room, cards on a phone.
            rows = page.get_by_label("Pipeline", exact=True).locator("li" if viewport else "tbody tr")
            expect(rows).to_have_count(int(count))


def test_filters_are_pills_that_can_be_undone(visit):
    page = settled(visit("/queue?tab=all"))
    chips = page.get_by_role("group", name="Filters")
    before = leads(page).count()
    chips.get_by_role("button", name="Min score").click()
    number = page.get_by_role("spinbutton", name="Min score")
    page.get_by_role("button", name="85+").click()
    expect(number).to_have_value("85")
    expect(page.get_by_role("slider", name="Min score")).to_have_value("85")
    number.fill("90")
    expect(page.get_by_role("slider", name="Min score")).to_have_value("90")
    page.keyboard.press("Escape")
    expect(number).to_be_hidden()
    expect(chips.get_by_role("button", name="Min score", exact=True)).to_be_focused()
    chips.get_by_role("button", name="Contact", exact=True).click()
    with page.expect_response(lambda response: "min_score=90&contact=email" in response.url):
        page.get_by_role("radio", name="Has email").click()
    expect(page).to_have_url("/queue?tab=all&min_score=90&contact=email")
    expect(chips.get_by_role("button", name="Remove filter: Score ≥ 90")).to_be_visible()
    until(page, f"document.querySelectorAll('main ul button[aria-current]').length < {before}")
    fewer = leads(page).count()
    chips.get_by_role("button", name="Clear all").click()
    expect(page).to_have_url("/queue?tab=all")
    page.get_by_role("button", name="Undo").click()
    expect(page).to_have_url("/queue?tab=all&min_score=90&contact=email")
    expect(leads(page)).to_have_count(fewer)
    chips.get_by_role("button", name="Remove filter: Has email").click()
    expect(page).to_have_url("/queue?tab=all&min_score=90")
    page.reload()
    expect(chips.get_by_role("button", name="Remove filter: Score ≥ 90")).to_be_visible()


def test_a_phone_gets_one_button_and_a_sheet(visit):
    page = settled(visit("/queue", viewport=PHONE, has_touch=True))
    page.get_by_role("button", name="Filters").click()
    sheet = page.get_by_role("dialog", name="Filters")
    expect(sheet.get_by_role("button", name=re.compile(r"^Show \d+ results$"))).to_be_visible()
    assert misfits(page) == []
    sheet.get_by_role("button", name="75+").click()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.closest('dialog') !== null")
    sheet.get_by_role("button", name=re.compile("^Show")).click()
    expect(sheet).to_be_hidden()
    expect(page.get_by_role("button", name="Filters (1)")).to_be_visible()
    assert misfits(page) == []


# The map ---------------------------------------------------------------------------------


def covered(page: Page) -> bool:
    """Whether anything lies over the credit for the map's data."""
    return page.evaluate("""() => { const node = document.querySelector('.leaflet-control-attribution'); const box = node.getBoundingClientRect();
      return box.width < 20 || [0.1, 0.5, 0.9].some((at) => !node.contains(document.elementFromPoint(box.x + box.width * at, box.y + box.height / 2))); }""")


def test_the_list_and_the_pins_follow_each_other(visit):
    page = settled(visit("/map"))
    rows = page.locator("[data-part=pins] li button")
    expect(rows.first).to_be_visible()
    rows.nth(3).hover()
    expect(page.locator(".map-lit")).to_have_count(1)  # the group its pin is in, as the map did not move
    page.mouse.move(5, 5)
    expect(page.locator(".map-lit")).to_have_count(0)
    title = rows.nth(3).locator("span.font-medium").inner_text()
    rows.nth(3).click()
    card = page.locator("[data-part=preview]")
    expect(card).to_contain_text(title)
    expect(page.locator(".map-pin.map-selected")).to_have_count(1)
    expect(card.get_by_role("button", name="Open details")).to_be_visible()
    assert not covered(page)
    page.keyboard.press("Escape")
    expect(card).to_be_hidden()
    page.locator(".map-pin:not(.map-selected)").first.hover()
    expect(page.locator("[data-part=pins] li button.border-line-strong")).to_have_count(1)


def test_deciding_from_the_map_with_the_keyboard(visit):
    page = settled(visit("/map"))
    waiting = page.locator("[data-part=pins] li button", has_text="High fit").first
    name = waiting.locator("span.font-medium").inner_text()
    waiting.focus()
    page.keyboard.press("Enter")
    card = page.locator("[data-part=preview]")
    expect(card.get_by_role("button", name="Approve")).to_be_enabled()
    page.keyboard.press("a")
    expect(page.get_by_role("status").get_by_text(f"Approved {name}")).to_be_visible()
    expect(card).to_contain_text("Approved")
    page.get_by_role("button", name="Undo", exact=True).click()
    expect(card.get_by_role("button", name="Skip")).to_be_enabled()


def test_an_area_can_be_searched_without_dragging(visit):
    page = settled(visit("/map"))
    page.get_by_role("button", name="Search this area").focus()
    page.keyboard.press("Enter")
    panel = page.get_by_role("region", name="Search an area")
    radius = panel.locator("output")
    before = radius.inner_text()
    smaller = panel.get_by_role("button", name="Smaller radius")
    smaller.focus()
    page.keyboard.press("Enter")
    expect(radius).not_to_have_text(before)
    page.get_by_role("button", name="Move the map").focus()
    page.keyboard.press("Enter")
    for name in ("Move left", "Zoom in"):
        page.get_by_role("button", name=name, exact=True).focus()
        page.keyboard.press("Enter")
    expect(panel.get_by_role("button", name="Find here")).to_be_enabled()
    assert not covered(page)


@pytest.mark.parametrize("viewport", [PHONE, TABLET], ids=["phone", "tablet"])
def test_nothing_covers_the_map_credit(visit, viewport):
    page = settled(visit("/map", viewport=viewport, has_touch=True))
    assert not covered(page)
    page.get_by_role("button", name=re.compile("^List")).click()
    rows = page.locator("[data-part=pins] li button")
    expect(rows.first).to_be_visible()
    assert not covered(page) and misfits(page) == []
    rows.first.click()
    expect(page.locator("[data-part=preview]").get_by_role("button", name="Open details")).to_be_visible()
    assert not covered(page) and misfits(page) == []
    page.get_by_role("button", name="Search this area").click()
    expect(page.get_by_role("region", name="Search an area")).to_be_visible()
    assert not covered(page) and misfits(page) == []


# Rules and link checks -------------------------------------------------------------------


def test_rules_are_sentences_that_can_be_changed_and_brought_back(visit):
    page = settled(visit("/learning"))
    text = "Skip channels where over 85% of uploads are Shorts"
    row = page.get_by_role("listitem").filter(has=page.get_by_text(text, exact=True))
    expect(row).to_contain_text("Auto-learned")
    expect(row).to_contain_text(re.compile(r"Learned from \d+ rejections · \d+ caught · Active since"))
    row.get_by_role("switch").click()
    expect(row).to_contain_text("Paused")
    row.get_by_role("button", name=re.compile("^Edit")).click()
    row.get_by_label("Threshold").fill("70")
    row.get_by_label("Action").select_option("penalty")
    sentence = "Take 15 points off channels where over 70% of uploads are Shorts"
    expect(row.locator("[aria-live]")).to_contain_text(sentence)
    row.get_by_role("button", name="Save").click()
    changed = page.get_by_role("listitem").filter(has_text="auto-deprioritized")
    expect(changed).to_contain_text("channels where over 70% of uploads are Shorts")
    changed.get_by_role("button", name=re.compile("^Delete")).click()
    expect(changed).to_have_count(0)
    page.get_by_role("button", name="Undo").click()
    expect(changed).to_have_count(1)


def test_a_suggestion_shows_who_taught_it_and_can_wait(visit):
    page = settled(visit("/learning"))
    box = page.locator("section", has=page.get_by_role("heading", name="Suggested filters"))
    box.get_by_role("button", name=re.compile(r"^See the \d+ leads that taught this")).click()
    first = box.locator("li li button").first
    expect(first).to_be_visible()
    name = first.inner_text()
    first.click()
    expect(page.get_by_role("dialog", name=f"Details for {name}")).to_be_visible()
    page.keyboard.press("Escape")
    box.get_by_role("button", name="Ignore").click()
    expect(box).to_have_count(0)
    page.get_by_role("button", name="Undo").click()
    expect(box).to_have_count(1)


def test_a_link_can_be_checked_at_once(visit):
    page = settled(visit("/outreach?tab=promos"))
    row = page.get_by_role("listitem").filter(has=page.get_by_text("Link missing", exact=True))
    expect(row).to_contain_text("Missing as of")
    dot = row.get_by_role("button", name=re.compile(r"^T\+24h: Live in description"))
    dot.focus()
    expect(page.locator("body > span", has_text="likes")).to_be_visible()  # the same with the keyboard as with a mouse
    row.get_by_role("button", name="Re-check now").click()
    expect(page.get_by_text("Checked just now")).to_be_visible()
    expect(page.get_by_text(re.compile("^(Checked|Missing as of) ")).first).to_be_visible()
