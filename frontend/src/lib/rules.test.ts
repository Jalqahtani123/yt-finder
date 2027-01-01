import { expect, test } from "vitest";
import { rule } from "../test/samples";
import { formatRuleHuman, ruleValue } from "./rules";
import { toPattern, toTyped } from "./ruleFields";

test.each([
  [{}, "Skip channels where over 85% of uploads are Shorts"],
  [{ operator: "lt", pattern: "0.1" }, "Skip channels where under 10% of uploads are Shorts"],
  [{ field: "subscribers", operator: "lt", pattern: "5000" }, "Skip channels under 5K subscribers"],
  [{ field: "subscribers", operator: "gt", pattern: "1500000" }, "Skip channels over 1.5M subscribers"],
  [{ field: "avg_views", operator: "lt", pattern: "800" }, "Skip channels with fewer than 800 average views"],
  [{ field: "engagement_rate", operator: "lt", pattern: "0.015" }, "Skip channels where under 1.5% of viewers like or comment"],
  [{ field: "language", operator: "equals", pattern: "pl" }, "Skip channels speaking Polish"],
  [{ field: "country", operator: "equals", pattern: "BR" }, "Skip channels based in Brazil"],
  [{ field: "text", operator: "contains", pattern: "giveaway" }, "Skip channels that mention “giveaway”"],
  [{ entity_type: "place", field: "attr.category", operator: "equals", pattern: "fast_food" }, "Skip places whose category is fast food"],
  [{ entity_type: "place", field: "attr.rating", operator: "lt", pattern: "3.5" }, "Skip places whose rating is below 3.5"],
  [{ entity_type: "business", field: "email", operator: "missing", pattern: "" }, "Skip businesses without an email"],
  [{ entity_type: "domain", field: "attr.server_type", operator: "missing", pattern: "" }, "Skip websites without a server type"],
  [{ entity_type: "place", field: "city", operator: "equals", pattern: "Porto" }, "Skip places in Porto"],
  [{ meta: { effect: "penalty", points: 20 } }, "Take 20 points off channels where over 85% of uploads are Shorts"],
  [{ field: "subscribers", operator: "lt", pattern: "5000", source: "learned", evidence_count: 4, meta: { effect: "penalty" } }, "You skipped 4 channels under 5K subscribers — auto-deprioritized"],
  [{ kind: "guidance", field: "", operator: "", pattern: "", description: "Prefer people who talk on camera." }, "Prefer people who talk on camera."],
  [{ kind: "trait", field: "", operator: "", pattern: "", description: "Dedicated videos do better." }, "Dedicated videos do better."],
] as const)("%o reads as a sentence", (shape, sentence) => {
  const text = formatRuleHuman(rule(shape));
  expect(text).toBe(sentence);
  expect(text).not.toMatch(/_|undefined|NaN|\bgt\b|\blt\b|learning\./);
});

test("where a rule came from can be part of the sentence", () => {
  const learned = rule({ field: "subscribers", operator: "lt", pattern: "5000", source: "learned", evidence_count: 4 });
  expect(formatRuleHuman(learned, true)).toBe("Skip channels under 5K subscribers (learned from 4 skips)");
  expect(formatRuleHuman(learned)).toBe("Skip channels under 5K subscribers");
});

test("values nobody expected stay readable", () => {
  expect(ruleValue("language", "zz1")).toBe("zz1");
  expect(ruleValue("subscribers", "many")).toBe("many");
  expect(ruleValue("subscribers", "")).toBe("");
});

test("shares are typed in percent and kept as 0 to 1", () => {
  expect(toPattern("percent", " 85 ", "shorts_ratio")).toBe("0.85");
  expect(toPattern("percent", "1.5", "engagement_rate")).toBe("0.015");
  expect(toPattern("percent", "a lot", "shorts_ratio")).toBe("");
  expect(toTyped("percent", "0.85")).toBe("85");
  expect(toPattern("code", "PL", "language")).toBe("pl");
  expect(toPattern("code", "br", "country")).toBe("BR");
});
