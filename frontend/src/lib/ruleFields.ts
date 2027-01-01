import { humanize } from "./entities";
import { t } from "./i18n";
import { isShare } from "./rules";
import type { EntityField, EntityKind } from "./types";

export type Operator = "contains" | "equals" | "gt" | "lt" | "missing";

/** One thing a filter can look at, and the ways it can be compared. */
export interface RuleField {
  field: string;
  label: string;
  operators: Operator[];
  /** How its value is typed in. Shares are typed as percent and kept as 0 to 1. */
  input: "text" | "code" | "number" | "percent";
}

const say = (key: "text" | "language" | "country" | "shorts" | "engagement" | "subscribers" | "views" | "city" | "email" | "phone" | "website") => t(`learning.fields.${key}`);

const CREATOR: RuleField[] = [
  { field: "text", label: say("text"), operators: ["contains"], input: "text" },
  { field: "language", label: say("language"), operators: ["equals"], input: "code" },
  { field: "country", label: say("country"), operators: ["equals"], input: "code" },
  { field: "shorts_ratio", label: say("shorts"), operators: ["gt", "lt"], input: "percent" },
  { field: "engagement_rate", label: say("engagement"), operators: ["lt", "gt"], input: "percent" },
  { field: "subscribers", label: say("subscribers"), operators: ["lt", "gt"], input: "number" },
  { field: "avg_views", label: say("views"), operators: ["lt", "gt"], input: "number" },
];

/** What filters for a type can look at. For anything but creators, its finders declare most of it. */
export function ruleFields(type: EntityKind, declared: EntityField[]): RuleField[] {
  if (type === "creator") return CREATOR;
  return [
    CREATOR[0],
    ...declared
      .filter((field) => !["url", "date", "boolean"].includes(field.type))
      .map((field): RuleField => {
        const number = field.type === "number" || field.type === "rating";
        return { field: `attr.${field.key}`, label: field.label, operators: number ? ["lt", "gt"] : ["equals", "contains"], input: number ? "number" : "text" };
      }),
    { field: "city", label: say("city"), operators: ["equals"], input: "text" },
    { field: "country", label: say("country"), operators: ["equals"], input: "code" },
    { field: "email", label: say("email"), operators: ["missing", "contains"], input: "text" },
    { field: "phone", label: say("phone"), operators: ["missing"], input: "text" },
    { field: "url", label: say("website"), operators: ["missing", "contains"], input: "text" },
  ];
}

/** A field an old rule uses that no finder declares any more still needs a name and its comparison. */
export const fieldFor = (fields: RuleField[], field: string, operator: string): RuleField =>
  fields.find((item) => item.field === field) ?? { field, label: humanize(field), operators: [operator as Operator], input: isShare(field) ? "percent" : ["gt", "lt"].includes(operator) ? "number" : "text" };

/** "85" typed as percent is 0.85 in the rule, and back. */
export function toPattern(input: RuleField["input"], typed: string, field: string): string {
  const text = typed.trim();
  if (input === "percent") return text === "" || Number.isNaN(Number(text)) ? "" : String(Number((Number(text) / 100).toFixed(4)));
  if (input === "code") return field === "country" ? text.toUpperCase() : text.toLowerCase();
  return text;
}
export const toTyped = (input: RuleField["input"], pattern: string): string => (input === "percent" && pattern.trim() !== "" && !Number.isNaN(Number(pattern)) ? String(Number((Number(pattern) * 100).toFixed(2))) : pattern);
