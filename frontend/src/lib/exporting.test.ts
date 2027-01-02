import { expect, it } from "vitest";
import { bytes } from "./format";
import { filtersOf, shown } from "./exporting";

it("turns the address of a list into the filters of an export", () => {
  expect(filtersOf("type=place&status=approved&reverse=true&min_score=70&tag=a&tag=b&platform=csv-import&attr=wifi%3Dyes&search=a%26b")).toEqual({
    type: "place", status: "approved", reverse: true, min_score: 70, tag: ["a", "b"], platform: ["csv-import"], attr: ["wifi=yes"], search: "a&b",
  });
  expect(filtersOf("")).toEqual({});
});

it("shows lists and groups of values as plain text", () => {
  expect([shown(null), shown(0), shown(["a", "b"]), shown({ rating: 4.5, tags: ["x", "y"] })]).toEqual(["", "0", "a; b", "rating: 4.5; tags: x, y"]);
});

it("names sizes the way people do", () => {
  expect([bytes(0), bytes(319_488), bytes(2_516_582), bytes(300 * 2 ** 20), bytes(1.5 * 2 ** 30)]).toEqual(["0 KB", "312 KB", "2.4 MB", "300 MB", "1.5 GB"]);
});
