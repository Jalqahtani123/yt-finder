import { expect, it } from "vitest";
import { viewQuery } from "./savedViews";

const of = (text: string) => viewQuery(new URLSearchParams(text));

it("says the same for the same view, in whatever order it was put together", () => {
  expect(of("min_score=75&type=place&tag=b&tag=a")).toBe("type=place&min_score=75&tag=a&tag=b");
  expect(of("tag=a&type=place&tag=b&min_score=75")).toBe(of("min_score=75&type=place&tag=b&tag=a"));
});

it("leaves out what is usual and what is about one lead", () => {
  expect(of("type=creator&tab=pending&creator=5&details=1&focus=3")).toBe("");
  expect(of("status=approved&entity=4")).toBe("tab=approved");
});
