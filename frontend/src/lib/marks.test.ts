import { expect, it } from "vitest";
import { groupMarks, ruleMarks } from "./marks";
import type { Rule } from "./types";

const days = Array.from({ length: 11 }, (_, n) => `2026-12-${String(n + 1).padStart(2, "0")}`);
const rule = (more: Partial<Rule>) => ({ kind: "filter", status: "active", description: "Skip Shorts > 85%", hits: 6, created_at: "2026-12-12T09:30:00+00:00", ...more }) as Rule;

it("tells what a rule did since it came", () => {
  expect(ruleMarks([rule({})])).toEqual([{ day: "2026-12-12", text: "Added “Skip Shorts > 85%” — 6 caught since" }]);
  expect(ruleMarks([rule({ description: "Skip “giveaway”" })])[0].text).toBe("Added “Skip ‘giveaway’” — 6 caught since");
  expect(ruleMarks([rule({ kind: "guidance", description: "Prefer demos" })])[0].text).toBe("Added “Prefer demos”");
  expect(ruleMarks([rule({ status: "suggested" }), rule({ status: "disabled" }), rule({ kind: "penalty" })])).toEqual([]);
});

it("puts marks where their day is, and close ones together", () => {
  const marks = ["2026-12-11", "2026-12-01", "2026-12-06", "2026-12-07", "2026-11-20"].map((day) => ({ day, text: day }));
  const groups = groupMarks(days, marks, 3);
  expect(groups.map((group) => group.at)).toEqual([0, 0.5, 1]);
  expect(groups[1].items.map((item) => item.day)).toEqual(["2026-12-06", "2026-12-07"]);
  expect(groupMarks([], marks, 3)).toEqual([]);
});
