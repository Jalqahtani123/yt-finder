import { languageName, percent, region } from "./format";
import { t, type MessageKey } from "./i18n";
import type { Creator, Entity, ScorePart } from "./types";

/** One bar of a score, with the sentence under it. */
export interface Factor {
  id: string;
  label: string;
  points: number;
  /** The number as it is shown: "+31", "−12", or a mark out of 100. */
  shown: string;
  /** How much of what it could be, 0 to 1. */
  share: number;
  reason: string;
  /** There was nothing to judge. The bar stays empty instead of showing a made-up value. */
  skipped?: boolean;
}

export interface Breakdown {
  factors: Factor[];
  /** Small print: who scored it, and what else the numbers need to add up. */
  notes: string[];
}

export type ScoreTone = "positive" | "warning" | "plain" | "danger";

/** 75 and up is good, 50 and up is worth a look. Red is only for a find that failed a check, not for a low number. */
export const scoreTone = (score: number, failed = false): ScoreTone => (failed ? "danger" : score >= 75 ? "positive" : score >= 50 ? "warning" : "plain");
export const TONE_TEXT: Record<ScoreTone, string> = { positive: "text-positive", warning: "text-warning", plain: "text-ink-secondary", danger: "text-danger" };

const signed = (points: number) => (points < 0 ? `−${Math.abs(points)}` : `+${points}`);

/** "an email, a phone number and a website" */
export function listing(items: string[]): string {
  if (items.length < 2) return items[0] ?? "";
  return t("common.listAnd", { items: items.slice(0, -1).join(", "), last: items.at(-1)! });
}

/** Several rules can take points. They share one bar, and it names each of them. */
function together(parts: ScorePart[]): ScorePart[] {
  const rules = parts.filter((part) => part.rule);
  if (rules.length < 2) return parts;
  const sum = rules.reduce((total, part) => total + part.points, 0);
  return [...parts.filter((part) => !part.rule), { key: "rule", points: sum, of: Math.abs(sum), rule: rules.map((part) => part.rule).join("; ") }];
}

/** Where scores start and where they stop are facts about the scale, not about this find. */
const SCALE: Record<string, MessageKey> = { start: "queue.why.start", limit: "queue.why.limit" };

function breakdown(parts: ScorePart[], marks: boolean, by: string, say: (part: ScorePart) => string): Breakdown {
  return {
    factors: together(parts.filter((part) => !(part.key in SCALE))).map((part) => ({
      id: part.key,
      label: t(`queue.factors.${part.key}` as MessageKey),
      points: part.points,
      shown: marks && part.points >= 0 ? String(part.points) : signed(part.points),
      share: part.of ? Math.min(1, Math.abs(part.points) / part.of) : 0,
      reason: part.rule ?? say(part),
      skipped: part.skipped,
    })),
    notes: [by, ...(marks ? [t("queue.why.marks")] : []), ...parts.filter((part) => part.key in SCALE).map((part) => t(SCALE[part.key], { points: part.points }))],
  };
}

export function creatorBreakdown(creator: Creator): Breakdown {
  const { scout, auditor, mode, model } = creator.committee;
  const heard = creator.spoken_confidence > 0;
  const declared = languageName(creator.declared_language);
  const say: Record<string, () => string> = {
    niche: () => scout?.summary ?? "",
    language: () =>
      heard
        ? t("queue.why.language", { language: languageName(creator.spoken_language) || t("common.unknown"), percent: percent(creator.spoken_confidence) })
        : [t("queue.why.noCaptions"), declared && t("queue.why.declared", { language: declared })].filter(Boolean).join(". "),
    region: () => (region(creator.country) ? t("queue.why.region", { country: region(creator.country) }) : t("queue.why.noRegion")),
    reach: () => t("queue.why.reach", { reach: percent(creator.view_sub_ratio), engagement: percent(creator.engagement_rate, 1) }),
    promo: () => t("queue.why.promo"),
    risk: () => auditor?.objections[0] ?? auditor?.summary ?? "",
    rival: () => t("queue.why.rival", { name: creator.competitor || t("common.unknown") }),
  };
  const ai = mode === "llm";
  const parts = creator.score_parts.map((part) => (part.key === "language" && !heard ? { ...part, skipped: true } : part));
  return breakdown(parts, ai, ai ? t("queue.byCommittee", { model: model ?? "" }) : t("queue.byRules"), (part) => say[part.key]?.() ?? "");
}

const CONTACT: Record<string, MessageKey> = { email: "queue.why.email", phone: "queue.why.phone", website: "queue.why.website", social: "queue.why.social" };

export function entityBreakdown(entity: Entity): Breakdown {
  const where = [entity.city, region(entity.country)].filter(Boolean).join(", ");
  const say = (part: ScorePart): string => {
    const words = part.words?.join(", ") ?? "";
    switch (part.key) {
      case "match":
        return words ? t("queue.why.match", { words }) : t("queue.why.noMatch");
      case "location":
        return words ? t("queue.why.place", { words }) : [where, t("queue.why.noPlace")].filter(Boolean).join(". ");
      case "contact":
        return part.have?.length ? t("queue.why.has", { items: listing(part.have.map((key) => t(CONTACT[key]))) }) : t("queue.why.noContact");
      case "details":
        return t("queue.why.details", { count: part.count ?? 0 });
      case "taste":
        return t("queue.why.taste", { liked: part.liked ?? 0, refused: part.refused ?? 0 });
      default:
        return t("queue.why.earlier");
    }
  };
  const by = entity.scored_by === "rules" ? t("queue.byRules") : entity.scored_by === "finder" ? t("queue.byFinder") : t("queue.committee.llm", { model: entity.scored_by });
  return breakdown(entity.score_parts, false, by, say);
}

export interface Debate {
  fits: string[];
  risks: string[];
  verdict: string;
}

const MOST = 5;
const unique = (lines: (string | false | undefined)[]) => [...new Set(lines.filter((line): line is string => !!line).map((line) => line.trim()))];

export function creatorDebate(creator: Creator): Debate {
  const { scout, auditor, closer } = creator.committee;
  const strengths = scout?.strengths ?? [];
  const objections = auditor?.objections ?? [];
  const said = objections.join(" ").toLowerCase();
  const mail = strengths.some((line) => /e-?mail/i.test(line));
  return {
    fits: unique([
      ...strengths,
      creator.competitor && t("queue.why.rival", { name: creator.competitor }),
      creator.integrity_badge === "verified" && t("queue.why.organic"),
      !mail && creator.email && t("queue.why.hasEmail"),
      !creator.email && creator.discord && t("queue.why.hasDiscord"),
      !!creator.speech.sponsors?.length && t("queue.why.sponsors", { names: creator.speech.sponsors.join(", ") }),
    ]).slice(0, MOST),
    risks: unique([
      ...objections,
      auditor?.similar_to_rejected && t("queue.committee.similar", { name: auditor.similar_to_rejected }),
      creator.integrity_badge === "suspected" && !objections.some((line) => creator.integrity_notes.some((note) => line.includes(note))) && (creator.integrity_notes[0] ?? t("queue.integrity.suspected")),
      creator.shorts_ratio >= 0.8 && !said.includes("shorts") && t("queue.why.shorts", { percent: percent(creator.shorts_ratio) }),
      !creator.email && !creator.discord && !said.includes("email") && t("queue.why.noContact"),
      ...creator.score_parts.filter((part) => part.rule).map((part) => part.rule),
    ]).slice(0, MOST),
    verdict: closer?.reasoning ?? "",
  };
}

export function entityDebate(entity: Entity): Debate {
  const { email, phone } = entity.contacts;
  const part = (key: string) => entity.score_parts.find((item) => item.key === key);
  const match = part("match");
  const taste = part("taste")?.points ?? 0;
  const place = part("location")?.words;
  return {
    fits: unique([
      !!match?.words?.length && t("queue.why.match", { words: match.words.join(", ") }),
      !!place?.length && t("queue.why.place", { words: place.join(", ") }),
      email && t("queue.why.hasEmail"),
      phone && t("queue.why.hasPhone"),
      entity.url && t("queue.why.hasWebsite"),
      taste > 0 && t("queue.why.likeApproved"),
    ]).slice(0, MOST),
    risks: unique([
      !!match && !match.words?.length && t("queue.why.noMatch"),
      !email && t("queue.why.noEmail"),
      !entity.url && t("queue.why.noWebsite"),
      taste < 0 && t("queue.why.likeRejected"),
      ...entity.score_parts.filter((item) => item.rule).map((item) => item.rule),
    ]).slice(0, MOST),
    verdict: entity.scored_by === "rules" ? "" : entity.ai_reason,
  };
}
