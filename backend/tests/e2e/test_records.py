"""Notes, exports, health, duplicates and looking into a backup before importing it."""

from __future__ import annotations

import csv
import io
import re

import pytest
from conftest import PASSWORD
from playwright.sync_api import Page, expect

from e2e.conftest import PHONE, misfits, settled


def details(page: Page):
    page.get_by_role("button", name=re.compile("^Details for")).first.click()
    drawer = page.get_by_role("dialog", name=re.compile("^Details for"))
    expect(drawer.locator("[data-part=notes]")).to_be_visible()
    return drawer


def toast(page: Page, text: str):
    return page.locator("[data-toast]", has_text=text)


def test_a_note_saves_itself_and_nothing_typed_is_lost(visit):
    page = settled(visit("/queue?tab=approved", allow=("ERR_FAILED", "409")))
    drawer = details(page)
    notes = drawer.locator("[data-part=notes]")
    field = notes.get_by_role("textbox", name="Add a note")
    field.click()
    page.keyboard.type("jkarsdex prefers Tuesdays")  # keys that decide elsewhere are only letters here
    expect(notes).to_contain_text("Editing…")
    expect(notes).to_contain_text("Saved just now")
    expect(notes.get_by_role("listitem")).to_have_count(0)  # not shown twice while it is being written
    page.keyboard.press("Tab")
    note = notes.get_by_role("listitem")
    expect(note).to_have_count(1)
    expect(field).to_have_value("")
    note.get_by_role("button", name=re.compile("^Pin")).click()
    expect(drawer.locator("[data-part=takeaway]")).to_contain_text("prefers Tuesdays")

    note.get_by_role("button", name="Edit note").click()
    edit = notes.get_by_role("textbox", name="Edit note")
    page.route("**/api/notes/*", lambda route: route.abort())
    edit.fill("jkarsdex prefers Fridays")
    expect(notes.get_by_role("alert")).to_contain_text("Save failed")
    assert page.evaluate("Object.keys(sessionStorage).some((key) => key.startsWith('scoutos.noteDraft.creator.'))")
    page.unroute("**/api/notes/*")
    notes.get_by_role("button", name="Try again").click()
    expect(notes).to_contain_text("Saved just now")
    assert not page.evaluate("Object.keys(sessionStorage).some((key) => key.startsWith('scoutos.noteDraft.'))")

    ref = page.evaluate("async () => (await (await fetch('/api/search?q=jkarsdex')).json()).notes[0]")
    page.request.patch(f"/api/notes/{ref['id']}", data={"body": "jkarsdex prefers Mondays"})  # somebody else
    edit.fill("jkarsdex prefers Sundays")
    expect(notes.get_by_role("alert")).to_contain_text("Someone else changed this note")
    notes.get_by_role("button", name="Use theirs").click()
    expect(edit).to_have_value("jkarsdex prefers Mondays")
    page.keyboard.press("Tab")
    expect(note).to_contain_text("prefers Mondays")

    note.get_by_role("button", name="Delete note").click()
    expect(note).to_have_count(0)
    toast(page, "Note deleted").get_by_role("button", name="Undo").click()
    expect(note).to_contain_text("prefers Mondays")
    expect(drawer.locator("[data-part=takeaway]")).to_contain_text("prefers Mondays")  # still pinned


def test_selected_rows_are_exported_without_formulas(visit, site):
    page = settled(visit("/queue?tab=approved"))
    lead = page.evaluate("async () => (await (await fetch('/api/creators?status=approved&sort=score')).json()).items[0]")  # fmt: skip
    page.request.post("/api/notes", data={"creator_id": lead["id"], "body": "=1+1", "pinned": True})
    boxes = page.locator("main ul input[type=checkbox]")
    boxes.nth(0).click()
    boxes.nth(1).click()
    page.get_by_role("region", name="Selection").get_by_role("button", name="Export").click()
    builder = page.get_by_role("dialog", name="Export")
    expect(builder.get_by_role("radio", name=re.compile("^Selected"))).to_be_checked()
    expect(builder.locator("tbody tr")).to_have_count(2)
    builder.get_by_role("button", name="Essential").click()
    builder.get_by_role("checkbox", name="Promo score").check()
    with page.expect_download() as saved:
        builder.get_by_role("button", name="Download 2 rows").click()
    data = saved.value.path().read_bytes()
    assert data.startswith(b"\xef\xbb\xbf") and saved.value.suggested_filename.startswith("scoutos-creators-")
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    assert rows[0]["name"] == lead["title"] and "promo_score" in rows[0]
    assert "'=1+1" in {row["pinned_note"] for row in rows}
    page.keyboard.press("Control+k")
    page.keyboard.type("export current")
    page.keyboard.press("Enter")
    expect(builder.get_by_role("radio", name="Current view")).to_be_checked()
    expect(builder.get_by_role("checkbox", name="Promo score")).to_be_checked()  # remembered


def test_duplicates_are_compared_and_left_to_a_person(visit):
    page = settled(visit("/queue"))
    page.get_by_role("button", name="1 possible duplicate").click()
    page.get_by_role("button", name="Compare").click()
    pair = page.get_by_role("dialog", name="Is this the same one twice?")
    expect(pair).to_contain_text("Same email address")
    pair.get_by_role("button", name="Keep both").click()
    expect(page.get_by_role("button", name=re.compile("possible duplicate"))).to_have_count(0)
    toast(page, "Kept both").get_by_role("button", name="Undo").click()
    expect(page.get_by_role("button", name="1 possible duplicate")).to_be_visible()

    page.get_by_role("button", name="1 possible duplicate").click()
    page.get_by_role("button", name="Compare").click()
    reach = pair.get_by_role("radiogroup", name="Reach").get_by_role("radio")
    reach.nth(0).check()
    expect(reach.nth(1)).not_to_be_checked()
    before = page.evaluate("async () => (await (await fetch('/api/creators?status=all')).json()).total")
    pair.get_by_role("button", name="Merge into one").click()
    expect(toast(page, "Merged into")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("possible duplicate"))).to_have_count(0)
    after = page.evaluate("async () => (await (await fetch('/api/creators?status=all')).json()).total")
    assert after == before - 1


def test_health_in_eight_facts_without_the_key(visit, site):
    page = settled(visit("/learning"))
    answers = []
    page.on("response", lambda r: "/system/diagnostics" in r.url and answers.append(r.text()))
    page.goto("/settings/health")
    settled(page)
    facts = page.locator("main dl").first
    for name in ("Version", "Database", "Free disk space", "Last backup", "Encryption key", "Plugins", "Background jobs", "Search index"):  # fmt: skip
        expect(facts.locator("dt", has_text=re.compile(f"^{name}$"))).to_be_visible()
    expect(facts).to_contain_text("Present")
    facts.get_by_role("button", name="Back up now").click()
    expect(facts).to_contain_text("1 kept")
    facts.get_by_role("button", name="Rebuild index").click()
    expect(toast(page, "Search index rebuilt")).to_be_visible()
    page.get_by_role("button", name="Storage maintenance").click()
    page.get_by_role("button", name=re.compile("^Checkpoint WAL")).click()
    expect(page.locator("[data-toast]", has_text=re.compile("given back|empty already"))).to_be_visible()
    key = site.ctx.settings.encryption_key or (site.ctx.settings.data_dir / ".encryption_key").read_text()
    assert answers and not [text for text in answers if key.strip() in text]


@pytest.fixture
def backup(visit) -> dict:
    page = visit("/settings/backups")
    made = page.request.post("/api/transfer/export", data={"password": PASSWORD}).json()
    data = page.request.get(f"/api/transfer/export/{made['token']}").body()
    return {"name": "backup.zip", "mimeType": "application/zip", "buffer": data}


def test_a_backup_shows_its_receipt_before_anything_changes(visit, backup):
    page = settled(visit("/settings/backups", allow=("400",)))
    chooser = page.locator("input[type=file]")
    chooser.set_input_files(backup)
    receipt = page.get_by_role("dialog", name="Replace everything with this backup?")
    expect(receipt).to_contain_text("Encryption key included: Yes")
    expect(receipt).to_contain_text("Fits this version")
    total = page.evaluate("async () => (await (await fetch('/api/creators?status=all')).json()).total")
    row = receipt.locator("dt", has_text=re.compile("^Creators$")).locator("xpath=following-sibling::dd")
    assert int(row.inner_text().replace(",", "")) >= total  # with the contacts of places, which the queue leaves out
    expect(receipt.get_by_role("button", name="Confirm import")).to_be_enabled()
    receipt.get_by_role("button", name="Cancel").click()
    expect(receipt).to_be_hidden()
    chooser.set_input_files({"name": "x.zip", "mimeType": "application/zip", "buffer": b"nothing"})
    expect(page.get_by_role("alert")).to_contain_text("not a ScoutOS export")


@pytest.mark.parametrize("theme", ["paper", "midnight-ink"])
def test_the_new_sheets_fit_a_phone(visit, backup, theme):
    page = settled(visit("/queue", viewport=PHONE, has_touch=True, storage={"scoutos.theme": theme}))
    details(page)
    assert misfits(page) == []
    page.keyboard.press("Escape")
    page.goto("/outreach")
    settled(page)
    page.get_by_role("button", name="Export").click()
    expect(page.get_by_role("dialog", name="Export").locator("tbody tr")).to_have_count(3)
    assert misfits(page) == []
    page.goto("/queue?type=place")
    settled(page)
    page.get_by_role("button", name="1 possible duplicate").click()
    page.get_by_role("button", name="Compare").click()
    expect(page.locator("[data-part=compare]")).to_be_visible()
    assert misfits(page) == []
    page.goto("/settings/backups")
    settled(page)
    page.locator("input[type=file]").set_input_files(backup)
    expect(page.locator("[data-part=receipt]")).to_be_visible()
    assert misfits(page) == []
