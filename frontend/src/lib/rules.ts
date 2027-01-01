import { humanize } from "./entities";
import { languageName, region } from "./format";
import { hasText, t, tCode, type MessageKey } from "./i18n";
import type { Rule } from "./types";

type Shape = Pick<Rule, "kind" | "field" | "operator" | "pattern" | "description" | "entity_type" | "meta"> & Partial<Pick<Rule, "source" | "evidence_count">>;

const SHARES = ["shorts_ratio", "engagement_rate"];
const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
const short = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
export const SOFT_POINTS = 15;
export const isShare = (field: string) => SHARES.includes(field);

/** "0.85" as "85%", "5000" as "5K", "pl" as "Polish", "board_game_cafe" as "board game cafe". */
export function ruleValue(field: string, pattern: string): string {
  const text = pattern.trim();
  if (field === "language") return languageName(text.toLowerCase()) || text;
  if (field === "country") return region(text.toUpperCase()) || text;
  const value = Number(text);
  if (!text || Number.isNaN(value)) return text.replace(/_/g, " ");
  if (isShare(field)) return `${number.format(value * 100)}%`;
  return Math.abs(value) >= 1000 ? short.format(value) : number.format(value);
}

/** The condition of a rule, in words: "where over 85% of uploads are Shorts". */
function condition({ field, operator, pattern }: Shape): string {
  const key = `learning.say.${field}_${operator}`;
  const value = ruleValue(field, pattern);
  if (hasText(key)) return t(key, { value });
  return t(`learning.say.any_${operator}` as MessageKey, { field: humanize(field).toLowerCase(), value });
}

/** A whole sentence for any rule, never a column name or an operator. What a person wrote stays as they wrote it. */
export function formatRuleHuman(rule: Shape, withSource = false): string {
  if (rule.kind !== "filter") return rule.description;
  const many = rule.entity_type === "creator" ? t("learning.say.channels") : tCode("entities.many", rule.entity_type).toLowerCase();
  const soft = rule.meta?.effect === "penalty";
  const learned = rule.source === "learned" && !!rule.evidence_count;
  const vars = { many, condition: condition(rule), count: rule.evidence_count ?? 0, points: rule.meta?.points ?? SOFT_POINTS };
  if (soft) return t(learned ? "learning.say.deprioritized" : "learning.say.penalty", vars);
  const sentence = t("learning.say.skip", vars);
  return withSource && learned ? t("learning.say.learnedFrom", { sentence, count: vars.count }) : sentence;
}
