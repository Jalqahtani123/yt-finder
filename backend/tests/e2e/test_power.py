"""The command palette, keys, selections, the composer, Undo, search, remembered views and sheets on a phone."""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, expect

from e2e.conftest import HOME_SERVER, PHONE, SMALL_PHONE, misfits, settled, until

FOCUS_INSIDE = "document.activeElement.closest('dialog') !== null"


def leads(page: Page):
    return page.locator("main ul button[aria-current]")


def names_of(page: Page) -> list[str]:
    return leads(page).locator(".font-medium").all_inner_texts()


def current(page: Page) -> str:
    return page.locator("main ul button[aria-current=true] .font-medium").inner_text()


def toast(page: Page, text: str | re.Pattern):
    return page.locator("[data-toast]", has_text=text)


def skip(page: Page) -> None:
    """S asks for how long. The last choice is for good."""
    page.keyboard.press("s")
    page.get_by_role("dialog", name="Skip or snooze").get_by_role("button", name="Skip for good").click()


def keep_still(page: Page) -> None:
    """Hold the pointer over the messages, which stops their clock."""
    page.locator("[data-toast]").last.hover()


# The command palette ---------------------------------------------------------------------


def test_the_palette_opens_anywhere_and_gives_the_focus_back(visit):
    page = settled(visit("/settings/workspace"))
    field = page.get_by_role("textbox", name="Name").first
    field.click()
    page.keyboard.press("Control+k")
    palette = page.get_by_role("dialog", name="Command palette")
    box = palette.get_by_role("combobox", name="Command palette")
    expect(box).to_be_focused()
    expect(palette).to_have_attribute("aria-modal", "true")
    expect(box).to_have_attribute("aria-expanded", "true")
    options = palette.get_by_role("listbox")
    assert box.get_attribute("aria-controls") == options.get_attribute("id")
    first = options.get_by_role("option").first
    expect(first).to_have_attribute("aria-selected", "true")
    expect(box).to_have_attribute("aria-activedescendant", first.get_attribute("id"))
    page.keyboard.press("ArrowUp")  # from the first to the last
    expect(options.get_by_role("option").last).to_have_attribute("aria-selected", "true")
    for key in ["Tab", "Shift+Tab", "Tab", "Tab"]:
        page.keyboard.press(key)
        assert page.evaluate(FOCUS_INSIDE)
    page.keyboard.press("Escape")
    expect(palette).to_be_hidden()
    expect(field).to_be_focused()


def test_the_palette_runs_commands_and_remembers_them(visit):
    page = settled(visit("/"))
    palette = page.get_by_role("dialog", name="Command palette")
    options = palette.get_by_role("option")

    def run(text: str) -> None:
        page.keyboard.press("Control+k")
        expect(palette).to_be_visible()
        page.keyboard.type(text)
        page.keyboard.press("Enter")

    run("theme forest")
    until(page, "document.documentElement.dataset.theme === 'forest'")
    run("audit")
    expect(page).to_have_url("/settings/audit")
    settled(page)
    run("density")
    until(page, "document.documentElement.dataset.density === 'compact'")
    run("run a finder")  # opens a list of its own
    expect(page.get_by_role("combobox", name="Command palette")).to_have_value("")
    expect(options.first).to_contain_text("Run CSV Import")
    page.keyboard.press("Backspace")  # an empty field goes back
    recent = palette.get_by_role("group", name="Used recently").get_by_role("option")
    expect(recent).to_have_text(["Switch density: Comfortable", "Settings: Audit log"])  # the theme is in use now
    page.keyboard.type("keyboard")
    page.keyboard.press("Enter")
    sheet = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(sheet).to_be_visible()
    page.keyboard.press("?")
    expect(sheet).to_be_hidden()
    assert len(json.loads(page.evaluate("localStorage.getItem('scoutos.palette.recents')"))) <= 5
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("button", name="Sign in")).to_be_visible()
    assert page.evaluate("localStorage.getItem('scoutos.palette.recents')") is None


def test_the_palette_knows_the_open_lead_and_finds_others(visit):
    page = settled(visit("/queue?type=place"))
    name = current(page)
    page.keyboard.press("Control+k")
    palette = page.get_by_role("dialog", name="Command palette")
    expect(palette.get_by_role("group", name="For the open lead")).to_contain_text(name)
    page.keyboard.type("dice cafe")
    hits = palette.get_by_role("group", name="Places & other").get_by_role("option")
    expect(hits.first).to_contain_text("Dice Cafe")
    expect(hits.first.locator("mark").first).to_have_text("Dice")


def test_export_from_the_palette_asks_for_the_password(visit):
    page = settled(visit("/"))
    page.keyboard.press("Control+k")
    page.keyboard.type("export backup")
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog", name="Export everything")
    expect(dialog.get_by_label("Your password")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page).to_have_url("/settings/backups")


# Keys ------------------------------------------------------------------------------------


def test_the_queue_can_be_worked_through_with_the_keyboard(visit):
    page = settled(visit("/queue"))
    names = names_of(page)
    page.keyboard.press("k")  # already at the top
    assert current(page) == names[0]
    page.keyboard.press("j")
    page.keyboard.press("ArrowDown")
    assert current(page) == names[2]
    page.keyboard.press("ArrowUp")
    assert current(page) == names[1]

    page.keyboard.press("d")
    drawer = page.get_by_role("dialog", name=re.compile("^Details for"))
    expect(drawer).to_contain_text(names[1])
    page.keyboard.press("d")
    expect(drawer).to_be_hidden()

    page.keyboard.press("r")  # the reasons take number keys at once
    reasons = page.get_by_role("dialog", name=re.compile("^Why reject"))
    expect(reasons).to_be_visible()
    page.keyboard.press("2")
    expect(reasons.get_by_role("radio").nth(1)).to_be_checked()
    page.keyboard.press("Enter")
    expect(reasons).to_be_hidden()
    keep_still(page)
    expect(page.get_by_role("tab", selected=True)).to_contain_text(str(len(names) - 1))
    assert current(page) == names[2]  # on to the next one
    toast(page, names[1]).get_by_role("button", name="Undo").click()
    expect(page.get_by_role("tab", selected=True)).to_contain_text(str(len(names)))

    page.mouse.move(5, 5)
    skip(page)
    keep_still(page)
    expect(toast(page, re.compile("Skipped|Snoozed|set aside"))).to_be_visible()
    toast(page, re.compile("Skipped|Snoozed|set aside")).get_by_role("button", name="Undo").click()
    expect(page.get_by_role("tab", selected=True)).to_contain_text(str(len(names)))


def test_typing_is_never_a_command(visit):
    page = settled(visit("/queue"))
    names = names_of(page)
    field = page.get_by_role("searchbox", name=re.compile("Find by name"))
    field.click()
    page.keyboard.type("jkarsdex?[")
    expect(field).to_have_value("jkarsdex?[")
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    expect(leads(page)).to_have_text([re.compile(re.escape(name)) for name in names])
    assert page.locator("aside").bounding_box()["width"] == 248
    page.locator("main h1").click()
    page.keyboard.press("?")
    sheet = page.get_by_role("dialog", name="Keyboard shortcuts")
    for group in ("Navigation", "Review queue", "Bulk selection", "General"):
        expect(sheet.get_by_role("region", name=group)).to_be_visible()
    page.keyboard.press("a")  # nothing is decided behind a dialog
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    expect(leads(page)).to_have_count(len(names))


def test_an_approved_lead_can_be_written_to_from_the_queue(visit):
    page = settled(visit("/queue?tab=approved"))
    page.keyboard.press("j")
    name = current(page)
    page.keyboard.press("e")
    dialog = page.get_by_role("dialog", name=name)
    expect(dialog.locator("[data-part=composer], article").first).to_be_visible()
    expect(page).to_have_url(re.compile(r"/queue\?tab=approved$"))  # still where we were
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


# Selections ------------------------------------------------------------------------------


def test_many_leads_are_decided_at_once_and_taken_back_together(visit):
    page = settled(visit("/queue"))
    boxes = page.locator("main ul input[type=checkbox]")
    bar = page.get_by_role("region", name="Selection")
    page.keyboard.press("x")
    boxes.nth(3).click(modifiers=["Shift"])
    expect(bar).to_contain_text("4 selected")
    assert page.evaluate("getSelection().toString()") == ""  # Shift did not mark the text
    everything = page.get_by_role("checkbox", name=re.compile("Select all"))
    assert everything.evaluate("node => node.indeterminate")
    page.keyboard.press("Escape")
    expect(bar).to_be_hidden()

    def waiting() -> list[int]:
        """Who the server says is left to review, best first."""
        return page.evaluate("async () => (await (await fetch('/api/creators?status=pending&sort=score')).json()).items.map((item) => item.id)")  # fmt: skip

    def settles(gone: list[int] = (), here: list[int] = ()) -> None:
        """An approval in the demo also finds new creators, so this looks for these ones and not for a number."""
        for _ in range(80):
            left = waiting()
            if not {*gone} & {*left} and {*here} <= {*left} and len(left) == leads(page).count():
                return
            page.wait_for_timeout(100)
        raise AssertionError(f"{gone} should be gone and {here} here, but these wait: {left}")

    boxes.nth(0).click()
    boxes.nth(2).click(modifiers=["Shift"])
    first, second, third = waiting()[:3]

    def banned_first(route):
        """Someone else bans one of them just before."""
        body = {"action": "ban", "reason": "LOW_QUALITY_OR_DEAD"}
        assert page.request.post(f"/api/creators/{second}/feedback", data=body).ok
        route.continue_()

    page.route("**/bulk-action", banned_first, times=1)
    page.keyboard.press("a")  # with a selection, a key is about all of it
    message = toast(page, "Approved 2. 1 unchanged (already banned)")
    expect(message).to_be_visible()
    keep_still(page)
    expect(bar).to_be_hidden()
    settles(gone=[first, second, third])
    message.get_by_role("button", name="Undo").click()
    settles(gone=[second], here=[first, third])

    first, second = waiting()[:2]
    boxes.nth(0).click()
    boxes.nth(1).click()
    bar.get_by_role("button", name="Reject").click()
    dialog = page.get_by_role("dialog", name="Why reject these 2?")
    page.keyboard.press("1")
    page.keyboard.press("Enter")
    expect(dialog).to_be_hidden()
    keep_still(page)
    settles(gone=[first, second])
    toast(page, "Rejected 2").get_by_role("button", name="Undo").click()
    settles(here=[first, second])


def test_rows_of_the_outreach_table_can_be_tagged_together(visit):
    page = settled(visit("/outreach?layout=table"))
    boxes = page.locator("main tbody input[type=checkbox]")
    boxes.nth(0).click()
    boxes.nth(1).click(modifiers=["Shift"])
    bar = page.get_by_role("region", name="Selection")
    expect(bar).to_contain_text("2 selected")
    bar.get_by_role("button", name="Add tag").click()
    page.keyboard.type("Autumn wave")
    page.keyboard.press("Escape")  # closes the list of tags, and keeps the rows
    expect(bar).to_contain_text("2 selected")
    bar.get_by_role("button", name="Add tag").click()
    page.keyboard.type("Autumn wave")
    page.keyboard.press("Enter")
    expect(toast(page, "Autumn wave")).to_be_visible()
    expect(bar).to_be_hidden()
    page.get_by_role("group", name="Filters").get_by_role("button", name="Tags").click()
    page.get_by_role("checkbox", name=re.compile("Autumn wave")).click()
    expect(page.get_by_role("checkbox", name=re.compile("Autumn wave"))).to_be_checked()
    page.keyboard.press("Escape")
    expect(page.locator("main tbody tr")).to_have_count(2)


# The composer ----------------------------------------------------------------------------


def draft(page: Page):
    page.get_by_role("region", name="Drafted").get_by_role("button").first.click()
    composer = page.locator("[data-part=composer]").first
    expect(composer).to_be_visible()
    return composer


def test_a_draft_cannot_go_out_with_a_hole_in_it(visit):
    page = settled(visit("/outreach?layout=board"))
    composer = draft(page)
    expect(composer).to_contain_text("Dry run — simulated approval")
    text = composer.get_by_role("textbox", name="Message")
    before = text.input_value()
    text.fill("word " * 60)
    counts = composer.locator("[data-part=counts]")
    expect(counts).to_contain_text("60 words")
    expect(counts).to_contain_text("~18 sec read")
    text.fill("word " * 151)
    expect(composer).to_contain_text("Longer than most replies favor — try Short")
    text.fill("Hi ")
    composer.get_by_role("button", name="First name").click()
    page.keyboard.type(", about {{budget}}")
    expect(text).to_have_value("Hi {{first_name}}, about {{budget}}")
    expect(composer.get_by_role("status")).to_contain_text("{{budget}}")
    expect(composer.get_by_role("button", name=re.compile("^Approve"))).to_be_disabled()
    composer.get_by_role("radio", name="Preview").click()
    preview = composer.locator("[data-part=preview]")
    expect(preview.locator("mark")).to_have_text("{{budget}}")
    expect(preview).not_to_contain_text("first_name")
    expect(preview).to_contain_text("reply STOP")
    composer.get_by_role("radio", name="Write").click()

    before = "Hi Copper,\n\nI hope you are doing well.\n\nYour last video made me write.\n\nWhat do you charge?\n\nSam"
    text.fill(before)
    composer.get_by_role("button", name="Direct").click()
    expect(text).not_to_have_value(before)
    composer.get_by_role("button", name="Revert").click()
    expect(text).to_have_value(before)
    expect(composer.get_by_role("button", name=re.compile("^Rewrite with"))).to_have_count(0)  # no AI is connected

    text.fill(before + "\n\nOne more thing.")
    page.keyboard.press("Escape")  # closed without saving: the text is still there
    expect(composer).to_be_hidden()
    expect(draft(page).get_by_role("textbox", name="Message")).to_have_value(before + "\n\nOne more thing.")


@pytest.mark.parametrize("host", ["127.0.0.1", HOME_SERVER])
def test_a_message_can_be_copied_also_over_plain_http(visit, site, host):
    page = visit("/login", signed_in=False) if host == HOME_SERVER else visit("/outreach?layout=board")
    if host == HOME_SERVER:
        home = site.url.replace("127.0.0.1", HOME_SERVER)
        page.context.add_cookies([{"name": c["name"], "value": c["value"], "url": home} for c in site.state["cookies"]])
        page.goto(f"{home}/outreach?layout=board")
        assert page.evaluate("isSecureContext") is False
    else:
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    settled(page)
    composer = draft(page)
    subject = composer.get_by_role("textbox", name="Subject").input_value()
    first_line = composer.get_by_role("textbox", name="Message").input_value().split("\n")[0]
    composer.get_by_role("button", name="Copy message").click()
    expect(composer.get_by_role("button", name="Copied")).to_be_visible()
    expect(composer.get_by_role("button", name="Copy message")).to_be_visible()  # after two seconds
    composer.get_by_role("textbox", name="Message").fill("")
    page.keyboard.press("Control+v")
    pasted = composer.get_by_role("textbox", name="Message").input_value()
    assert pasted.startswith(f"{subject}\n\n{first_line}")
    composer.get_by_role("textbox", name="Message").fill(pasted.removeprefix(f"{subject}\n\n"))


def test_a_card_moves_without_being_dragged(visit):
    page = settled(visit("/outreach?layout=board"))
    column = page.get_by_role("region", name="Approved")
    card = column.get_by_role("button", name=re.compile("^Move ")).first
    name = re.match("Move (.*) to another stage", card.get_attribute("aria-label")).group(1)
    card.focus()
    page.keyboard.press("Enter")
    page.get_by_role("dialog", name=re.compile("^Move ")).get_by_role("button", name="Declined").click()
    expect(page.get_by_role("region", name="Declined")).to_contain_text(name)


# Undo ------------------------------------------------------------------------------------


def test_undo_waits_while_it_is_looked_at_and_says_when_it_fails(visit):
    page = settled(visit("/queue", allow=("500",)))
    count = leads(page).count()
    skip(page)
    message = page.locator("[data-toast]")
    message.get_by_role("button", name="Undo").focus()
    page.wait_for_timeout(5600)  # longer than it would stay by itself
    expect(message).to_be_visible()
    page.route("**/undo?*", lambda route: route.fulfill(status=500, json={"detail": "The disk is full"}))
    with page.expect_response(re.compile(r"/api/creators\?")):  # the list is read again, so it shows what is true
        page.keyboard.press("Enter")
    expect(page.get_by_role("alert")).to_contain_text("The disk is full")
    expect(page.get_by_role("tab", selected=True)).to_contain_text(str(count - 1))


def test_undo_goes_by_itself_without_motion(visit):
    page = settled(visit("/queue", reduced_motion="reduce"))
    page.mouse.move(5, 5)
    skip(page)
    message = page.locator("[data-toast]")
    expect(message).to_be_visible()
    page.wait_for_timeout(4200)
    expect(message).to_be_visible()
    expect(message).to_be_hidden(timeout=2000)


# Search ----------------------------------------------------------------------------------


def test_search_finds_everything_from_anywhere(visit):
    page = settled(visit("/plugins"))
    page.keyboard.press("/")
    field = page.get_by_role("combobox", name="Search")
    expect(field).to_be_focused()
    page.keyboard.type("cinder")
    results = page.get_by_role("listbox", name="Results")
    people = results.get_by_role("group", name="Creators").get_by_role("option")
    expect(people.first.locator("mark").first).to_have_text("Cinder")
    name = people.nth(1).locator("span.truncate").first.inner_text()
    page.keyboard.press("ArrowDown")
    expect(people.nth(1)).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile(r"/queue\?.*focus="))
    settled(page)
    expect(page.locator("article, [data-part=score]").first).to_be_visible()
    expect(page.locator("main")).to_contain_text(name)
    page.keyboard.press("/")
    page.keyboard.type("dice cafe")
    expect(results.get_by_role("group", name="Places & other").get_by_role("option").first).to_be_visible()
    page.keyboard.press("Escape")  # first empties the field, then leaves it
    expect(field).to_have_value("")
    page.keyboard.press("Escape")
    expect(field).not_to_be_focused()


# Remembered views ------------------------------------------------------------------------


def test_two_quick_changes_are_both_kept(visit):
    """On a slow computer the second click comes before the page has drawn the first one."""
    page = settled(visit("/queue"))
    page.evaluate("""() => {
      [...document.querySelectorAll('[role=tab]')].find((tab) => tab.textContent.startsWith('Approved')).click();
      const sort = document.querySelector('main select'); sort.value = 'newest'; sort.dispatchEvent(new Event('change', { bubbles: true }));
    }""")
    expect(page).to_have_url(re.compile(r"tab=approved.*sort=newest"))
    expect(page.get_by_role("tab", selected=True)).to_contain_text("Approved")


def test_pages_open_the_way_they_were_left(visit):
    page = settled(visit("/queue"))
    page.get_by_role("tab", name=re.compile("^Approved")).click()
    page.get_by_role("combobox", name="Sort").select_option("newest")
    page.get_by_role("group", name="Filters").get_by_role("button", name="Min score").click()
    page.get_by_role("button", name="85+").click()
    page.keyboard.press("Escape")
    menu = page.locator("aside")
    menu.get_by_role("link", name="Learning Lab").click()
    settled(page)
    page.get_by_role("tab", name=re.compile("^Searches")).click()
    menu.get_by_role("link", name="Review queue").click()
    expect(page.get_by_role("tab", selected=True)).to_contain_text("Approved")
    expect(page).to_have_url(re.compile("min_score=85"))
    expect(page.get_by_role("combobox", name="Sort")).to_have_value("newest")
    page.reload()
    settled(page)
    expect(page).to_have_url(re.compile("tab=approved"))

    page.goto("/queue?tab=rejected")  # a link shows exactly what it says
    settled(page)
    expect(page.get_by_role("tab", selected=True)).to_contain_text("Rejected")
    expect(page.get_by_role("combobox", name="Sort")).to_have_value("score")
    assert "min_score" not in page.url
    page.goto("/learning")
    settled(page)
    expect(page.get_by_role("tab", selected=True)).to_contain_text("Searches")

    page.goto("/settings/appearance")
    theme = page.evaluate("document.documentElement.dataset.theme")
    page.get_by_role("button", name="Reset saved layout").click()
    assert page.evaluate("Object.keys(localStorage).filter((key) => key.startsWith('scoutos.view.'))") == []
    assert page.evaluate("document.documentElement.dataset.theme") == theme
    page.goto("/queue")
    settled(page)
    expect(page.get_by_role("tab", selected=True)).to_contain_text("To review")


def test_the_map_is_where_it_was_left(visit):
    page = settled(visit("/map"))
    expect(page.locator(".leaflet-marker-icon").first).to_be_visible()
    page.get_by_role("button", name="Zoom in", exact=True).click()
    page.get_by_role("button", name=re.compile("^Rejected")).click()
    until(page, "!!Object.entries(localStorage).find(([key, value]) => key.startsWith('scoutos.view.') && JSON.parse(value).map.at && JSON.parse(value).map.hidden.length)")  # fmt: skip
    page.wait_for_timeout(500)
    saved = "JSON.parse(Object.entries(localStorage).find(([key]) => key.startsWith('scoutos.view.'))[1]).map"
    left = page.evaluate(saved)
    page.reload()
    settled(page)
    expect(page.get_by_role("button", name=re.compile("^Rejected"))).to_have_attribute("aria-pressed", "false")
    page.wait_for_timeout(500)
    found = page.evaluate(saved)
    assert found["at"]["zoom"] == left["at"]["zoom"] and found["hidden"] == left["hidden"]
    assert abs(found["at"]["lat"] - left["at"]["lat"]) < 0.01


# Phones ----------------------------------------------------------------------------------


@pytest.mark.parametrize("viewport", [PHONE, SMALL_PHONE], ids=["iphone", "android"])
def test_every_sheet_fits_a_phone_and_keeps_the_keyboard(visit, viewport):
    page = settled(visit("/queue", viewport=viewport, has_touch=True))

    def check(opener, name: str | re.Pattern) -> None:
        opener.click()
        sheet = page.get_by_role("dialog", name=name)
        expect(sheet).to_be_visible()
        page.wait_for_timeout(320)  # it slides in
        box = sheet.bounding_box()
        assert box["width"] == viewport["width"] and box["y"] + box["height"] == viewport["height"], name
        assert box["height"] <= viewport["height"] * 0.881, name
        assert misfits(page) == [], name
        for key in ["Shift+Tab", *["Tab"] * 12]:
            page.keyboard.press(key)
            assert page.evaluate(FOCUS_INSIDE), name
        page.keyboard.press("Escape")
        expect(sheet).to_be_hidden()
        expect(opener).to_be_focused()
        opener.click()
        sheet.get_by_role("button", name="Close dialog").click()  # without a gesture
        expect(sheet).to_be_hidden()

    check(page.get_by_role("button", name="More actions"), "More actions")
    check(page.get_by_role("button", name=re.compile("^Filters")), "Filters")
    check(page.get_by_role("button", name=re.compile("^Reject")), re.compile("^Why reject"))
    page.goto("/outreach?layout=board")
    settled(page)
    check(page.get_by_role("button", name=re.compile("^Move ")).first, re.compile("^Move "))


def test_a_phone_selects_only_after_asking_to(visit):
    page = settled(visit("/queue", viewport=PHONE, has_touch=True))
    expect(page.locator("main").get_by_role("checkbox")).to_have_count(0)
    page.get_by_role("button", name="Select", exact=True).click()
    rows = page.locator("main ul li")
    rows.nth(0).get_by_role("button").first.click()  # in this mode a tap anywhere on the row marks it
    rows.nth(1).get_by_role("checkbox").click()
    bar = page.get_by_role("region", name="Selection")
    expect(bar).to_contain_text("2 selected")
    assert misfits(page) == []
    nav = page.get_by_role("navigation", name="Main").last.bounding_box()
    page.wait_for_timeout(320)
    box = bar.bounding_box()
    assert box["y"] + box["height"] <= nav["y"]  # above the tab bar
    page.get_by_role("button", name="Done", exact=True).click()
    expect(bar).to_be_hidden()


def test_search_fills_a_phone(visit):
    page = settled(visit("/learning", viewport=PHONE, has_touch=True))
    opener = page.get_by_role("button", name="Search", exact=True)
    assert opener.bounding_box()["width"] >= 44
    opener.click()
    page.keyboard.type("dice cafe")
    sheet = page.get_by_role("dialog", name="Search")
    expect(sheet.get_by_role("option").first).to_be_visible()
    assert misfits(page) == []
    page.keyboard.press("Escape")
    expect(sheet).to_be_hidden()
    expect(opener).to_be_focused()


@pytest.mark.parametrize("path", ["/outreach?layout=table", "/learning?tab=searches", "/settings/audit", "/settings/team", "/settings/blacklist", "/settings/dnc"])  # fmt: skip
def test_wide_tables_are_cards_on_a_phone(visit, path):
    page = settled(visit(path, viewport=SMALL_PHONE, has_touch=True))
    if path.endswith("dnc"):
        page.get_by_role("textbox", name="Email or domain").fill("a-rather-long-address.for-a-phone@example.com")
        page.get_by_role("button", name="Add").click()
    cards = page.locator("main ul[aria-label] > li")
    expect(cards.first).to_be_visible()
    expect(page.locator("main table")).to_have_count(0)
    assert misfits(page) == []
    clipped = "nodes => nodes.filter((node) => node.scrollWidth > node.clientWidth + 1 && getComputedStyle(node).display !== 'inline').map((node) => node.textContent)"  # fmt: skip
    assert cards.locator("dt, dd").evaluate_all(clipped) == []
