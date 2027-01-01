import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { shot } from "../test/samples";
import { linkStatus } from "./linkStatus";

beforeEach(() => void vi.useFakeTimers({ now: new Date("2027-01-01T12:00:00Z") }));
afterEach(() => void vi.useRealTimers());

const at = (time: string) => `2027-01-01T${time}:00+00:00`;
const ok = shot({ status: "ok", link_present: true, taken_at: at("10:00"), due_at: at("10:00") });

test("the four states, each with its time", () => {
  expect(linkStatus({ snapshots: [ok] })).toMatchObject({ state: "live", text: "Checked 2 hr. ago" });
  expect(linkStatus({ snapshots: [{ ...ok, status: "missing_link", link_present: false }] })).toMatchObject({ state: "missing", text: expect.stringMatching(/^Missing as of Jan 1, 2027/) as string });
  expect(linkStatus({ snapshots: [{ ...ok, status: "gone", link_present: null }] })!.state).toBe("missing");
  expect(linkStatus({ snapshots: [shot({ due_at: "2027-01-13T12:00:00+00:00" })] })).toMatchObject({ state: "pending", text: "Next check due in 12 days" });
  expect(linkStatus({ snapshots: [shot({ status: "missed", due_at: at("08:00"), detail: "ScoutOS was not running at the time" })] })).toMatchObject({ state: "failed", text: expect.stringMatching(/^Failed Jan 1, 2027.* — ScoutOS was not running at the time$/) as string });
});

test("the latest look wins, whatever its place in the plan", () => {
  const gone = shot({ label: "Now", status: "missing_link", link_present: false, taken_at: at("11:00"), due_at: at("11:00") });
  const later = shot({ label: "T+30d", due_at: "2027-01-30T00:00:00+00:00" });
  expect(linkStatus({ snapshots: [gone, ok, later] })!.state).toBe("missing");
  expect(linkStatus({ snapshots: [ok, later] })!.state).toBe("live");
});

test("nothing planned yet, or a check that is due", () => {
  expect(linkStatus({ snapshots: [] })).toBeNull();
  expect(linkStatus({ snapshots: [shot({ due_at: at("11:59") })] })!.text).toBe("Check is due now");
});
