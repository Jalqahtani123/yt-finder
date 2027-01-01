import { ago, dateTime } from "./format";
import { t } from "./i18n";
import type { Promo, Snapshot } from "./types";

export type LinkState = "live" | "missing" | "pending" | "failed";
export interface LinkStatus {
  state: LinkState;
  text: string;
  /** The exact moment, for hovering and for screen readers. */
  exact: string;
}

export function statusOf(status: Snapshot["status"], taken: boolean, present: boolean | null = null): LinkState {
  if (status === "missed") return "failed";
  if (status === "pending" || !taken) return "pending";
  return status === "ok" && present !== false ? "live" : "missing";
}

export function shotStatus(shot: Snapshot): LinkStatus {
  const state = statusOf(shot.status, !!shot.taken_at, shot.link_present);
  const at = shot.taken_at ?? shot.due_at;
  const text = {
    live: () => t("outreach.links.checked", { when: ago(at) }),
    missing: () => t("outreach.links.missingAt", { when: dateTime(at) }),
    pending: () => (new Date(at).getTime() <= Date.now() ? t("outreach.links.due") : t("outreach.links.dueAt", { when: ago(at) })),
    failed: () => t("outreach.links.failedAt", { when: dateTime(at), why: shot.detail }),
  }[state]();
  return { state, text, exact: dateTime(at) };
}

/** What is known about the sponsor link right now: the last look that was taken, or the next one that is due. */
export function linkStatus(promo: Pick<Promo, "snapshots">): LinkStatus | null {
  const past = promo.snapshots.filter((shot) => shot.status !== "pending").sort((a, b) => (b.taken_at ?? b.due_at).localeCompare(a.taken_at ?? a.due_at));
  const next = promo.snapshots.filter((shot) => shot.status === "pending").sort((a, b) => a.due_at.localeCompare(b.due_at));
  const shot = past[0] ?? next[0];
  return shot ? shotStatus(shot) : null;
}
