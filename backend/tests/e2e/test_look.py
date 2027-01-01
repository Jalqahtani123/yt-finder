"""Themes, density, menu and the promise that nothing is cut off or too small to tap, on every page."""

from __future__ import annotations

import pytest
from playwright.sync_api import expect

from e2e.conftest import DESKTOP, PHONE, ROUTES, settled

THEMES = ("graphite", "paper", "forest", "midnight-ink")
# When the theme was set and when the first pixel was drawn, both measured by the browser.
TIMES = """
window.themeAt = undefined; window.shifts = 0;
new MutationObserver(() => { if (window.themeAt === undefined && document.documentElement?.dataset.theme) window.themeAt = performance.now(); })
  .observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-theme"] });
new PerformanceObserver((list) => list.getEntries().forEach((entry) => { window.shifts += entry.value; })).observe({ type: "layout-shift", buffered: true });
"""
theme_of = "document.documentElement.dataset.theme"


@pytest.mark.parametrize("theme", ["paper", "forest"])
def test_a_saved_theme_is_there_before_the_first_paint(visit, theme):
    page = visit("/settings/appearance", storage={"scoutos.theme": theme})
    page.context.add_init_script(TIMES)
    page.reload()
    settled(page)
    assert page.evaluate(theme_of) == theme
    page.wait_for_function("performance.getEntriesByName('first-paint').length > 0")
    first_paint = page.evaluate("performance.getEntriesByName('first-paint')[0].startTime")
    assert page.evaluate("window.themeAt") < first_paint
    order = page.evaluate("[...document.head.children].map((node) => node.getAttribute('src') ?? node.rel ?? '')")
    assert order.index("/theme.js") < order.index("stylesheet")


def test_switching_the_theme_moves_nothing(visit):
    page = settled(visit("/settings/appearance", color_scheme="dark"))
    page.evaluate(TIMES)
    page.wait_for_timeout(300)
    before = page.evaluate("window.shifts")
    for name, theme in (
        ("Paper", "paper"),
        ("Forest", "forest"),
        ("Midnight Ink", "midnight-ink"),
        ("Graphite", "graphite"),
    ):
        page.get_by_role("radio", name=name).click()
        assert page.evaluate(theme_of) == theme
        page.wait_for_timeout(120)
    assert page.evaluate("window.shifts") == before
    page.get_by_role("radio", name="Graphite").press("ArrowRight")  # a group of choices works with the arrow keys
    assert page.evaluate(theme_of) == "paper"


def test_the_system_decides_until_a_theme_is_chosen(visit):
    light, dark = (visit("/settings/appearance", color_scheme=s) for s in ("light", "dark"))
    assert (light.evaluate(theme_of), dark.evaluate(theme_of)) == ("paper", "graphite")
    light.emulate_media(color_scheme="dark")
    light.wait_for_function(f"{theme_of} === 'graphite'")  # still following
    chosen = visit("/settings/appearance", color_scheme="light", storage={"scoutos.theme": "forest"})
    chosen.emulate_media(color_scheme="dark")
    chosen.wait_for_timeout(200)
    assert chosen.evaluate(theme_of) == "forest"
    chosen.get_by_role("button", name="Follow system").click()
    assert chosen.evaluate(theme_of) == "graphite" and chosen.evaluate("localStorage.getItem('scoutos.theme')") is None


def test_the_old_light_and_dark_setting_is_kept(visit):
    page = visit("/", color_scheme="dark", storage={"scoutos-theme": "light"})
    assert page.evaluate(theme_of) == "paper" and page.evaluate("localStorage.getItem('scoutos.theme')") == "paper"


def test_the_light_switch_returns_to_the_dark_theme_used_before(visit):
    page = settled(visit("/", storage={"scoutos.theme": "forest", "scoutos.theme.lastDark": "forest"}))
    page.get_by_role("button", name="Switch to the light theme").click()
    assert page.evaluate(theme_of) == "paper"
    page.get_by_role("button", name="Switch to the dark theme").click()
    assert page.evaluate(theme_of) == "forest"


def test_density_is_kept_and_never_shrinks_what_a_thumb_needs(visit):
    page = settled(visit("/settings/appearance"))
    rows = page.get_by_role("list", name="Preview").get_by_role("listitem")
    tall = rows.first.bounding_box()["height"]
    page.get_by_role("radio", name="Compact").click()
    assert rows.first.bounding_box()["height"] <= tall - 10
    page.reload()
    assert page.evaluate("document.documentElement.dataset.density") == "compact"
    button = page.get_by_role("button", name="Follow system")
    small = button.bounding_box()["height"]
    page.set_viewport_size(PHONE)
    assert small < 30 and button.bounding_box()["height"] >= 44


def test_the_menu_folds_to_icons_and_stays_that_way(visit):
    page = settled(visit("/"))
    menu = page.locator("aside")
    assert menu.bounding_box()["width"] == 248
    page.keyboard.press("[")
    expect(menu).to_have_css("width", "64px")
    queue = menu.get_by_role("link", name="Review queue")
    box = queue.bounding_box()
    assert box["width"] == box["height"] == 40
    queue.hover()
    expect(page.locator("body > span", has_text="Review queue")).to_be_visible()
    page.reload()
    expect(menu).to_have_css("width", "64px")
    page.get_by_role("button", name="Search or jump to").click()
    page.keyboard.type("[")  # typing is never a command
    page.keyboard.press("Escape")
    expect(menu).to_have_css("width", "64px")


def test_the_phone_menu_keeps_the_keyboard_inside_and_gives_it_back(visit):
    page = settled(visit("/", viewport=PHONE, has_touch=True))
    more = page.get_by_role("button", name="More")
    more.focus()
    page.keyboard.press("Enter")
    drawer = page.get_by_role("dialog", name="Menu")
    expect(drawer).to_be_visible()
    inside = "document.activeElement.closest('dialog') !== null"
    for key in ["Shift+Tab", *["Tab"] * 25]:
        page.keyboard.press(key)
        assert page.evaluate(inside)
    page.keyboard.press("Escape")
    expect(drawer).to_be_hidden()
    expect(more).to_be_focused()
    more.click()
    drawer.get_by_role("link", name="Learning Lab").click()
    expect(page).to_have_url("/learning")
    expect(drawer).to_be_hidden()


# Every page ------------------------------------------------------------------------------

# A control may look small if the area that reacts to a finger is large enough. Links inside a sentence are exempt.
SMALL = """() => [...document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, [role=switch], [role=radio], [role=tab]')].flatMap((node) => {
  const box = node.getBoundingClientRect(); let { width, height } = box; const style = getComputedStyle(node);
  if (width < 2 || height < 2 || style.visibility === 'hidden' || node.closest('[inert], .leaflet-container, .sr-only') || (node.matches('a') && style.display === 'inline')) return [];
  const around = getComputedStyle(node, '::after');
  if (around.content !== 'none' && around.position === 'absolute') { width = Math.max(width, parseFloat(around.width) || 0); height = Math.max(height, parseFloat(around.height) || 0); }
  const label = node.matches('input') && node.closest('label')?.getBoundingClientRect();
  if (label) { width = Math.max(width, label.width); height = Math.max(height, label.height); }
  return width >= 43.5 && height >= 43.5 ? [] : [`${node.tagName.toLowerCase()} "${(node.getAttribute('aria-label') || node.textContent).trim().slice(0, 30)}" ${Math.round(width)}x${Math.round(height)}`];
})"""


@pytest.mark.parametrize("viewport", [PHONE, {"width": 768, "height": 1024}, DESKTOP, {"width": 1920, "height": 1080}], ids=lambda v: str(v["width"]))  # fmt: skip
def test_every_page_fits(visit, viewport):
    """No sideways scrolling anywhere, and on a phone nothing smaller than 44 by 44."""
    phone = viewport["width"] < 768
    page = visit("/", viewport=viewport, has_touch=phone, reduced_motion="reduce")
    wrong = []
    for number, route in enumerate(ROUTES):
        page.evaluate("(theme) => localStorage.setItem('scoutos.theme', theme)", THEMES[number % 4])
        page.goto(route)
        settled(page)
        if (over := page.evaluate("document.documentElement.scrollWidth - innerWidth")) > 0:
            wrong.append(f"{route} is {over}px too wide")
        if phone and (small := page.evaluate(SMALL)):
            wrong.append(f"{route}: {small[:6]}")
    assert not wrong, "\n".join(wrong)
