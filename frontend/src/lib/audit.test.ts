import { expect, it } from "vitest";
import { describe as tell } from "./audit";
import type { AuditEntry } from "./types";

const entry = (action: string, detail: Record<string, unknown> = {}, more: Partial<AuditEntry> = {}): AuditEntry => ({ id: 1, actor: "owner", action, entity_type: "", entity_id: "", detail, ip: "", created_at: "2027-01-02T10:00:00+00:00", ...more });
const said = (...args: Parameters<typeof entry>) => tell(entry(...args)).text;

it("says what changed from what to what", () => {
  expect(tell(entry("creator.approve", { title: "Pixel Forge", status: "approved", was: { status: "pending" } }))).toEqual({ text: "Approved “Pixel Forge”", changes: [{ label: "Status", from: "to review", to: "approved" }], note: undefined });
  expect(tell(entry("user.update", { name: "sam", role: "REVIEWER", is_active: true, was: { role: "READ_ONLY" } })).changes).toEqual([{ label: "Role", from: "view-only", to: "reviewer" }]);
  expect(tell(entry("creator.reject", { title: "A", reason: "TOO_BIG_OR_SMALL", note: "far too big" })).note).toMatch(/ · far too big$/);
});

it("has a sentence for the examples people ask about", () => {
  expect(said("rule.update", { status: "paused", description: "Skip Shorts > 85%", was: { status: "active" } })).toBe("Rule paused: Skip Shorts > 85%");
  expect(said("duplicate_merged", { absorbed: 41, moved: { notes: 3 } }, { entity_type: "creator", entity_id: "18" })).toBe("Merged duplicate #41 into #18 (notes kept: 3)");
  expect(said("auth.reset_requested")).toBe("Password reset file generated");
  expect(said("lead.bulk", { did: "reject", ids: [1, 2, 3], skipped: 0 })).toBe("Rejected 3 leads at once");
  expect(said("lead.bulk", { did: "undo tag", ids: [1, 2], tag: "Madrid" })).toBe("Took the tag “Madrid” off 2 leads");
  expect(said("integration.test", { ok: false }, { entity_type: "integration", entity_id: "youtube" })).toContain("does not work");
});

it("never shows braces, also for what it does not know", () => {
  const odd = { nested: { deep: [1, 2], list: ["a"] }, who: null };
  for (const action of ["somebody.did_something", "settings.update", "promo.update", "template.create", "lead.bulk", "views.update"]) expect(said(action, odd, { entity_type: "template", entity_id: "7" })).not.toMatch(/[{}[\]]|undefined|null|object/);
  expect(said("somebody.did_something", {}, { entity_type: "template", entity_id: "7" })).toBe("Somebody did something: template #7");
});
