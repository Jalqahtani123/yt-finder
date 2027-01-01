import { expect, test } from "vitest";
import { fromParams, isFiltered, NO_FILTERS, pillsOf, toParams, toQuery, type LeadFilters } from "./filters";

const full: LeadFilters = { score: 75, contact: "email", notes: "pinned", tags: ["priority", "none"], picks: { platform: ["youtube", "twitch"], city: ["São Paulo"], "attr.category": ["a=b & c"] } };

test("an address holds every filter and gives it back", () => {
  expect(fromParams(new URLSearchParams(toParams(full)))).toEqual(full);
  expect(fromParams(new URLSearchParams(""))).toEqual(NO_FILTERS);
  expect(isFiltered(NO_FILTERS)).toBe(false);
});

test("nonsense in an address is left out", () => {
  const filters = fromParams(new URLSearchParams("min_score=-5&contact=pigeon&notes=&tag=&attr=nothing&platform="));
  expect(filters).toMatchObject({ score: 0, contact: "", notes: "", tags: [] });
  expect(toQuery(filters)).toBe("");
  expect(fromParams(new URLSearchParams("min_score=9999")).score).toBe(100);
});

test("the server gets its own names, and what only the page filters is kept here", () => {
  expect(toQuery({ ...NO_FILTERS, picks: { source: ["map-places-scout"], stage: ["replied"] } })).toBe("&platform=map-places-scout");
  expect(toQuery(full)).toContain("&attr=category%3Da%3Db%20%26%20c");
});

test("each filter is one pill that takes only itself away", () => {
  const pills = pillsOf(full, [{ key: "attr.category", label: "Category", options: [] }], [{ slug: "priority", name: "Priority", tone: "accent" }]);
  expect(pills.map((pill) => pill.text)).toEqual(["Score ≥ 75", "Has email", "Platform: YouTube", "Platform: Twitch", "City: São Paulo", "Category: A=b & c", "Tag: Priority", "Untagged", "Pinned takeaway"]);
  expect(pills[2].without.picks.platform).toEqual(["twitch"]);
  expect(pills[4].without.picks).not.toHaveProperty("city");
  expect(pills[0].without).toEqual({ ...full, score: 0 });
});
