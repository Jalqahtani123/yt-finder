import { dateTime, money } from "./format";
import { humanize } from "./entities";
import { t, tCode, type MessageKey } from "./i18n";
import { statusOf } from "./linkStatus";
import type { Snapshot, TimelineEvent } from "./types";
import type { Tone } from "../components/ui";

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));

/** One event as a plain sentence, with the colour of its dot. */
export function headline(event: TimelineEvent): { text: string; tone: Tone } {
  const { type, values: v } = event;
  const say = (key: string, vars?: Record<string, string | number>) => t(`queue.timeline.says.${key}` as MessageKey, vars);
  const reason = () => tCode("queue.reasons", text(v.reason)) || tCode("entities.reasons", text(v.reason));
  switch (type) {
    case "found":
      if (v.rival) return { text: say("foundRival", { name: text(v.rival) }), tone: "info" };
      if (v.query) return { text: say("foundQuery", { query: text(v.query) }), tone: "info" };
      return { text: say("foundSource", { source: humanize(text(v.source)) }), tone: "info" };
    case "scored":
      return { text: v.by === "rules" ? say("scoredRules", { score: text(v.score) }) : v.by === "finder" ? say("scoredFinder", { score: text(v.score) }) : say("scored", { score: text(v.score), by: text(v.by) }), tone: "info" };
    case "approve":
    case "strong_approve":
      return { text: say(type), tone: "positive" };
    case "reject":
    case "ban":
      return { text: v.reason ? say(`${type}Because`, { reason: reason() }) : say(type), tone: "danger" };
    case "browser":
      return v.status === "needs_human" ? { text: say("needsHuman"), tone: "warning" } : v.status === "failed" ? { text: say("browserFailed"), tone: "danger" } : { text: say("browser", { steps: text(v.steps) }), tone: "accent" };
    case "drafted":
      return { text: Number(v.step) === 0 ? say("drafted") : Number(v.step) >= 10 ? say("answer") : say("followUp", { n: text(v.step) }), tone: "neutral" };
    case "reply":
      return { text: v.label ? say("replyAs", { label: tCode("outreach.replies", text(v.label)) }) : say("reply"), tone: "positive" };
    case "booked":
      return { text: v.price ? say("bookedFor", { price: money(Number(v.price), text(v.currency) || "USD") }) : say("booked"), tone: "positive" };
    case "check": {
      const state = statusOf(v.status as Snapshot["status"], true);
      return { text: say("check", { label: text(v.label), status: t(`outreach.links.${state}`) }), tone: state === "live" ? "positive" : "danger" };
    }
    case "stage":
      return { text: say("stage", { stage: tCode("outreach.stages", text(v.stage)) }), tone: "accent" };
    case "snoozed":
      return { text: v.until ? say("snoozedUntil", { when: dateTime(text(v.until)) }) : say("snoozed"), tone: "warning" };
    case "tagged":
    case "untagged":
      return { text: say(type, { tag: text(v.tag) }), tone: "neutral" };
    case "merged":
      return { text: say("merged", { title: text(v.title) }), tone: "neutral" };
    default:
      return { text: say(type), tone: TONES[type] ?? "neutral" };
  }
}

const TONES: Record<string, Tone> = { filtered: "warning", sent: "accent", simulated: "accent", approved_email: "accent", live: "positive", note: "neutral" };
