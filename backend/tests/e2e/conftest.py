"""The real app in a real browser. Needs the built web app: run `npm run build` in frontend first.

Without a build these tests are skipped, so the backend can be tested alone. CI sets SCOUTOS_E2E=required, which turns
that skip into a failure.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
import uvicorn
from conftest import PASSWORD, make_settings
from playwright.sync_api import Browser, BrowserContext, Page, expect, sync_playwright

import scoutos
from scoutos.main import create_app

ROUTES = (
    "/", "/queue", "/queue?type=place", "/map", "/browser", "/outreach", "/outreach?tab=templates",
    "/outreach?tab=promos", "/outreach?tab=calendar", "/learning", "/plugins", "/integrations", "/settings/appearance",
    "/settings/workspace", "/settings/campaigns", "/settings/competitors", "/settings/network", "/settings/blacklist",
    "/settings/budget", "/settings/tracking", "/settings/dnc", "/settings/features", "/settings/alerts",
    "/settings/team", "/settings/backups", "/settings/health", "/settings/audit",
)  # fmt: skip
PHONE = {"width": 390, "height": 844}
SMALL_PHONE = {"width": 360, "height": 800}
DESKTOP = {"width": 1280, "height": 800}
HOME_SERVER = "scoutos.test"  # the same server under a name that is not this computer, so plain HTTP is not trusted
expect.set_options(timeout=8000)


@pytest.fixture(scope="session")
def chromium() -> Iterator[Browser]:
    if not (Path(scoutos.__file__).parent / "static" / "index.html").is_file():
        reason = "the web app is not built"
        pytest.fail(reason) if os.environ.get("SCOUTOS_E2E") == "required" else pytest.skip(reason)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("BROWSER_EXECUTABLE_PATH") or None,
            args=[f"--host-resolver-rules=MAP {HOME_SERVER} 127.0.0.1"],
        )
        yield browser
        browser.close()


@pytest.fixture(scope="module")
def site(chromium: Browser, tmp_path_factory) -> Iterator[SimpleNamespace]:
    """One server with the demo workspace for each file, and a browser that is signed in to it."""
    app = create_app(make_settings(tmp_path_factory.mktemp("e2e"), update_check=False))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the server did not start"
        time.sleep(0.02)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    context = chromium.new_context(base_url=url)
    for path, body in (("auth/setup", {"username": "owner", "password": PASSWORD}), ("onboarding/demo", {})):
        assert context.request.post(f"/api/{path}", data=body).ok
    state = context.storage_state()
    context.close()
    yield SimpleNamespace(url=url, state=state, ctx=app.state.ctx)
    server.should_exit = True
    thread.join(20)


@pytest.fixture
def visit(chromium: Browser, site) -> Iterator[Callable[..., Page]]:
    """Open a page in a fresh browser profile. The test fails on any error the page reports."""
    contexts: list[BrowserContext] = []
    problems: list[str] = []

    def visit(path: str = "/", viewport: dict | None = None, signed_in: bool = True, storage: dict | None = None, allow: tuple[str, ...] = (), **options) -> Page:  # fmt: skip
        context = chromium.new_context(
            base_url=site.url, viewport=viewport or DESKTOP, storage_state=site.state if signed_in else None, **options
        )
        contexts.append(context)
        for key, value in (storage or {}).items():
            context.add_init_script(f"if (!localStorage.getItem({key!r})) localStorage.setItem({key!r}, {value!r})")
        page = context.new_page()
        page.set_default_timeout(8000)

        def report(text: str) -> None:
            if not any(part in text for part in ("favicon", "tile.openstreetmap.org", *allow)):
                problems.append(f"{path}: {text[:300]}")

        page.on("pageerror", lambda error: report(f"uncaught {error}"))
        page.on("console", lambda m: m.type == "error" and report(f"{m.text} {m.location.get('url', '')}"))
        page.goto(path)
        return page

    yield visit
    for context in contexts:
        context.close()
    assert not problems, problems


def settled(page: Page) -> Page:
    """Wait for the page's own content, not only its frame."""
    page.locator("main :is(h1, h2)").first.wait_for()
    page.locator("main .skeleton").first.wait_for(state="detached")
    return page


def until(page: Page, condition: str) -> None:
    """Wait for a condition on the page. Playwright's own version needs eval, which the app's security policy refuses."""
    for _ in range(160):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"never became true: {condition}")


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


# A panel that is still growing into place is smaller than it will be. Spinners and clocks never end, so they are left out.
ARRIVED = """() => Promise.all(document.getAnimations().filter((a) => a.effect.getComputedTiming().endTime <= 400).map((a) => a.finished.catch(() => null))).then(() => null)"""


def misfits(page: Page) -> list[str]:
    """What is wider than the screen, and on a phone what is too small to tap, in whatever is open now."""
    page.evaluate(ARRIVED)
    wrong = []
    if (over := page.evaluate("document.documentElement.scrollWidth - innerWidth")) > 0:
        wrong.append(f"{over}px too wide")
    if page.viewport_size["width"] < 768:
        wrong += page.evaluate(SMALL)[:6]
    return wrong
