import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { clean, remember, resetViews, USUAL, viewOf } from "./viewState";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => {
  resetViews();
  vi.useRealTimers();
});

test.each([[null], [undefined], [[]], ["text"], [7], [{ queue: null, map: [], outreach: "x" }]])("%o becomes the usual view", (stored) => {
  expect(clean(stored)).toEqual(USUAL);
});

test("each wrong value becomes the usual one and the right ones stay", () => {
  const view = clean({
    queue: { type: "spaceship", tab: "<script>", sort: "newest", reversed: "yes", width: 9999, filters: { score: 75, contact: "pigeon", tags: ["a", 5], picks: { platform: ["youtube"], evil: ["x"] } } },
    map: { at: { lat: 91, lng: 0, zoom: 4 }, list: "open", hidden: ["pending", 3, "<b>"], radius: -5 },
    dashboard: { days: 8 },
  });
  expect(view.queue).toMatchObject({ type: "creator", tab: "pending", sort: "newest", reversed: false, width: 272 });
  expect(view.queue.filters).toEqual({ score: 75, contact: "", notes: "", tags: ["a"], picks: { platform: ["youtube"] } });
  expect(view.map).toEqual({ at: null, list: null, hidden: ["pending"], radius: 1500, width: 320 });
  expect(view.dashboard.days).toBe(30);
  expect(clean({ map: { at: { lat: 38.7, lng: -9.1, zoom: 12 } } }).map.at).toEqual({ lat: 38.7, lng: -9.1, zoom: 12 });
});

test("many changes are written once, and each workspace has its own", () => {
  const write = vi.spyOn(Storage.prototype, "setItem");
  for (let zoom = 3; zoom < 15; zoom++) remember(1, "map", { at: { lat: 1, lng: 2, zoom } });
  remember(2, "queue", { tab: "approved" });
  expect(write).not.toHaveBeenCalled();
  vi.advanceTimersByTime(300);
  expect(write).toHaveBeenCalledTimes(2);
  expect(JSON.parse(localStorage.getItem("scoutos.view.1.v1")!).map.at.zoom).toBe(14);
  expect(viewOf(1).queue.tab).toBe("pending");
  expect(viewOf(2).queue.tab).toBe("approved");
});

test("closing the page writes what was waiting", () => {
  remember(1, "queue", { width: 300 });
  dispatchEvent(new Event("pagehide"));
  expect(localStorage.getItem("scoutos.view.1.v1")).toContain('"width":300');
});

test("a full or blocked store is no reason to fail", () => {
  vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new DOMException("full", "QuotaExceededError");
  });
  vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
    throw new DOMException("blocked", "SecurityError");
  });
  expect(viewOf(3)).toEqual(USUAL);
  remember(3, "queue", { tab: "approved" });
  vi.advanceTimersByTime(300);
  expect(viewOf(3).queue.tab).toBe("approved");
});

test("a reset keeps the theme, the density and everything else", () => {
  for (const key of ["scoutos.theme", "scoutos.density", "scoutos.sidebar.collapsed", "other"]) localStorage.setItem(key, "x");
  remember(1, "queue", { tab: "approved" });
  vi.advanceTimersByTime(300);
  resetViews();
  vi.advanceTimersByTime(1000);
  expect(viewOf(1)).toEqual(USUAL);
  expect(Object.keys(localStorage).sort()).toEqual(["other", "scoutos.density", "scoutos.sidebar.collapsed", "scoutos.theme"]);
});

test("keeps the width of each split pane within what is usable", () => {
  const widths = (width: unknown) => [clean({ queue: { width }, map: { width }, browser: { width } })].flatMap((view) => [view.queue.width, view.map.width, view.browser.width]);
  expect(widths(400)).toEqual([400, 400, 400]);
  for (const wrong of [100, 5000, "400", NaN, null]) expect(widths(wrong)).toEqual([272, 320, 320]);
});
