import { whole } from "./format";
import { t } from "./i18n";
import type { Rule } from "./types";

export interface Mark {
  /** As in the trend: 2026-12-12. */
  day: string;
  text: string;
}
export interface MarkGroup {
  /** Along the chart, from 0 to 1. */
  at: number;
  items: Mark[];
}

/** The rules that are in use, on the day they came. */
export const ruleMarks = (rules: Rule[]): Mark[] =>
  rules
    .filter((rule) => rule.status === "active" && rule.kind !== "penalty")
    .map((rule) => {
      const said = rule.description.replace(/“/g, "‘").replace(/”/g, "’"); // it stands in quotes itself
      return { day: rule.created_at.slice(0, 10), text: rule.kind === "filter" ? t("learning.charts.added", { rule: said, count: whole(rule.hits) }) : t("learning.charts.advice", { rule: said }) };
    });

/** Marks that would lie on top of each other become one, at the day of the first. */
export function groupMarks(days: string[], marks: Mark[], apart: number): MarkGroup[] {
  const groups: { index: number; items: Mark[] }[] = [];
  for (const mark of [...marks].sort((a, b) => a.day.localeCompare(b.day))) {
    const index = days.indexOf(mark.day);
    if (index < 0) continue; // from before the chart begins
    const last = groups.at(-1);
    if (last && index - last.index < apart) last.items.push(mark);
    else groups.push({ index, items: [mark] });
  }
  return groups.map(({ index, items }) => ({ at: days.length > 1 ? index / (days.length - 1) : 0, items }));
}
