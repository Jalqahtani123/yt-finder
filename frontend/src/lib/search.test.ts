import { expect, test } from "vitest";
import { hrefOf, marked, type Hit } from "./search";

const hit = (over: Partial<Hit>): Hit => ({ kind: "creator", id: 5, ref: "creator:5", title: "", subtitle: "", detail: "", entity_type: "creator", score: 1, status: "", mapped: false, ...over });

test("the typed words are marked as plain pieces of text", () => {
  expect(marked("Quiet Pixel plays", "pix qui")).toEqual([
    { text: "Qui", hit: true },
    { text: "et ", hit: false },
    { text: "Pix", hit: true },
    { text: "el plays", hit: false },
  ]);
  expect(marked("<img src=x onerror=alert(1)>", "img")).toEqual([{ text: "<", hit: false }, { text: "img", hit: true }, { text: " src=x onerror=alert(1)>", hit: false }]);
  expect(marked("a (b) c", "(b)").filter((part) => part.hit)).toEqual([{ text: "(b)", hit: true }]);
  expect(marked("abc", "")).toEqual([{ text: "abc", hit: false }]);
  expect(marked("", "x")).toEqual([{ text: "", hit: false }]);
});

test("each kind of result leads somewhere that shows it", () => {
  expect(hrefOf(hit({}))).toBe("/queue?focus=5");
  expect(hrefOf(hit({ kind: "entity", ref: "entity:9", entity_type: "place", mapped: true }))).toBe("/map?focus=9");
  expect(hrefOf(hit({ kind: "entity", ref: "entity:9", entity_type: "domain" }))).toBe("/queue?type=domain&focus=9");
  expect(hrefOf(hit({ kind: "note", ref: "entity:9", entity_type: "place" }))).toBe("/queue?type=place&focus=9&details=1");
  expect(hrefOf(hit({ kind: "draft", id: 77 }))).toBe("/outreach?focus=5");
});
