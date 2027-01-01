import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, test, vi } from "vitest";
import { creator, entity } from "../test/samples";
import { CreatorVerdict } from "./CreatorCard";
import { EntityVerdict } from "./EntityCard";

vi.mock("../lib/session", () => ({ useWorkspace: () => ({ currency: "USD" }), useCan: () => true }));

const show = (node: ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{node}</QueryClientProvider>);
const card = () => document.querySelector<HTMLElement>("[data-part=score]")!;

test("a creator's bars add up to the score, which is shown once", () => {
  show(<CreatorVerdict creator={creator()} />);
  expect(within(card()).getAllByText("78")).toHaveLength(1);
  expect(within(card()).getAllByRole("listitem").map((item) => item.querySelector(".tnum")!.textContent)).toEqual(["+31", "+17", "+10", "+20"]);
  expect(card()).toHaveTextContent("Strong fit");
  expect(card()).toHaveTextContent("Speaks English, 93% sure from the captions");
  expect(card()).toHaveTextContent("Scored by workspace rules");
});

test("the committee is named when it did the work, and marks are not sums", () => {
  const base = creator();
  show(<CreatorVerdict creator={{ ...base, committee: { ...base.committee, mode: "llm", model: "a-model" }, score_parts: [{ key: "niche", points: 88, of: 100 }, { key: "risk", points: -12, of: 100 }] }} />);
  expect(card()).toHaveTextContent("Scored by Scout, Auditor & Closer with a-model");
  expect(card()).toHaveTextContent("Each mark is out of 100");
  expect(within(card()).getByText("88")).toBeInTheDocument();
  expect(within(card()).getByText("−12")).toHaveClass("text-warning");
});

test("no captions are said to be missing instead of made up", () => {
  show(<CreatorVerdict creator={creator({ spoken_confidence: 0 })} />);
  const row = within(card()).getByText("Language").closest("li")!;
  expect(row).toHaveTextContent("Language check skipped — no captions found");
  expect(row.querySelector(".border-dashed")).not.toBeNull();
});

test.each([
  [92, {}, "text-positive", "Strong fit"],
  [74, {}, "text-warning", "Worth a look"],
  [49, {}, "text-ink-secondary", "Weak fit"],
  [92, { integrity_badge: "suspected" }, "text-danger", "Failed a check"],
  [92, { status: "banned" }, "text-danger", "Failed a check"],
] as const)("a score of %i with %o has its own colour and word", (ai_score, more, tone, word) => {
  show(<CreatorVerdict creator={creator({ ai_score, ...more })} />);
  expect(within(card()).getByText(String(ai_score))).toHaveClass(tone);
  expect(card()).toHaveTextContent(word);
});

test("both sides of a creator, with the price band", () => {
  const base = creator({ shorts_ratio: 0.9, email: "", competitor: "Rival Co" });
  show(<CreatorVerdict creator={base} />);
  const debate = document.querySelector<HTMLElement>("[data-part=debate]")!;
  expect(debate).toHaveTextContent("Videos reach 30% of subscribers");
  expect(debate).toHaveTextContent("Already promotes Rival Co");
  expect(debate).toHaveTextContent("90% of uploads are Shorts");
  expect(debate).toHaveTextContent("No way to contact them found yet");
  expect(debate).toHaveTextContent("Fair rate: $12 to $25 per 1,000 views");
});

test("nothing to worry about is said calmly", () => {
  show(<CreatorVerdict creator={creator()} />);
  expect(screen.getByText("No red flags found in recent uploads or channel metrics.")).toBeInTheDocument();
});

test("a place has its own bars and no word about video prices", () => {
  const { container } = show(<EntityVerdict entity={entity()} />);
  const labels = within(card()).getAllByRole("listitem").map((item) => item.querySelector("p span")!.textContent);
  expect(labels).toEqual(["Category match", "Location relevance", "Contact completeness", "Details & hours", "Rule deductions"]);
  expect(within(card()).getByText("−6")).toBeInTheDocument();
  expect(card()).toHaveTextContent("Every find starts at 40 points");
  expect(container.textContent).not.toMatch(/CPM|1,000 views|Dedicated|Shorts/);
});
