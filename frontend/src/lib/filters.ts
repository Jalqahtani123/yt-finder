import { useMemo } from "react";
import { useSearchParams } from "react-router";
import { humanize } from "./entities";
import { region } from "./format";
import { t, tCode } from "./i18n";
import type { LeadTag } from "./types";

/** What a list can be narrowed by, whatever it lists. */
export interface LeadFilters {
  score: number;
  contact: "" | "email" | "chat" | "missing";
  notes: "" | "any" | "pinned";
  tags: string[];
  /** Chosen values per facet: platform, integrity, source, city, country, and fields of a finder as "attr.category". */
  picks: Record<string, string[]>;
}

export interface Facet {
  key: string;
  label: string;
  /** Several values at once, where the server can take them. */
  multi?: boolean;
  options: { value: string; label: string; count?: number }[];
}

export const NO_FILTERS: LeadFilters = { score: 0, contact: "", notes: "", tags: [], picks: {} };
export const UNTAGGED = "none";
export const SCORE_STEPS = [0, 60, 75, 85] as const;
const MANY = ["platform", "integrity", "source"];
const PICKS = [...MANY, "city", "country", "stage"];
export const isMulti = (key: string) => MANY.includes(key);

/** The same names as in the API, so an address and a request read alike. Finders are `source` here and `platform` there. */
export function toParams(filters: LeadFilters): [string, string][] {
  const { score, contact, notes, tags, picks } = filters;
  return [
    ...(score ? [["min_score", String(score)] as [string, string]] : []),
    ...(contact ? [["contact", contact] as [string, string]] : []),
    ...(notes ? [["notes", notes] as [string, string]] : []),
    ...tags.map((tag): [string, string] => ["tag", tag]),
    ...Object.entries(picks).flatMap(([key, values]) => values.map((value): [string, string] => (key.startsWith("attr.") ? ["attr", `${key.slice(5)}=${value}`] : [key, value]))),
  ];
}

export function fromParams(params: URLSearchParams): LeadFilters {
  const one = <T extends string>(name: string, known: readonly T[]) => known.find((value) => value === params.get(name)) ?? ("" as const);
  const picks: Record<string, string[]> = {};
  for (const key of PICKS) if (params.has(key)) picks[key] = params.getAll(key).filter(Boolean);
  for (const pair of params.getAll("attr")) {
    const [key, ...rest] = pair.split("=");
    if (key && rest.length) picks[`attr.${key}`] = [rest.join("=")];
  }
  return {
    score: Math.min(100, Math.max(0, Math.round(Number(params.get("min_score")) || 0))),
    contact: one("contact", ["email", "chat", "missing"] as const),
    notes: one("notes", ["any", "pinned"] as const),
    tags: params.getAll("tag").filter(Boolean),
    picks,
  };
}

/** For a request: "&min_score=75&contact=email". How far outreach has got is filtered on the page that shows it. */
export const toQuery = (filters: LeadFilters): string =>
  toParams(filters)
    .filter(([name]) => name !== "stage")
    .map(([name, value]) => `&${name === "source" ? "platform" : name}=${encodeURIComponent(value)}`)
    .join("");

/** The filters live in the address, so a view can be linked to and the back button returns to it. */
export function useFilters(): [LeadFilters, (next: LeadFilters) => void] {
  const [params, setParams] = useSearchParams();
  const text = params.toString();
  const filters = useMemo(() => fromParams(new URLSearchParams(text)), [text]);
  const set = (next: LeadFilters) =>
    setParams(
      (old) => {
        const kept = [...old].filter(([name]) => !["min_score", "contact", "notes", "tag", "attr", ...PICKS].includes(name));
        return new URLSearchParams([...kept, ...toParams(next)]);
      },
      { replace: true },
    );
  return [filters, set];
}

/** The picks with one facet changed. A facet with nothing chosen is left out, so an unused filter is never on. */
export const withPick = (picks: LeadFilters["picks"], key: string, values: string[]): LeadFilters["picks"] =>
  Object.fromEntries([...Object.entries(picks).filter(([name]) => name !== key), ...(values.length ? [[key, values] as const] : [])]);

export interface Pill {
  id: string;
  text: string;
  /** The filters with this one taken away. */
  without: LeadFilters;
}

/** A value as people say it. */
export function valueLabel(key: string, value: string): string {
  if (key === "integrity") return tCode("queue.integrity", value);
  if (key === "platform") return tCode("queue.sources", value);
  if (key === "country") return region(value) || value;
  if (key === "stage") return tCode("outreach.stages", value);
  return key === "city" ? value : humanize(value);
}

/** One removable pill for each filter that is on. */
export function pillsOf(filters: LeadFilters, facets: Facet[], tags: LeadTag[]): Pill[] {
  const pills: Pill[] = [];
  if (filters.score) pills.push({ id: "score", text: t("queue.filters.scoreAt", { score: filters.score }), without: { ...filters, score: 0 } });
  if (filters.contact) pills.push({ id: "contact", text: t(`queue.filters.contacts.${filters.contact}`), without: { ...filters, contact: "" } });
  for (const [key, values] of Object.entries(filters.picks)) {
    const label = facets.find((facet) => facet.key === key)?.label ?? humanize(key);
    for (const value of values) {
      const left = values.filter((other) => other !== value);
      pills.push({ id: `${key}=${value}`, text: t("queue.filters.is", { name: label, value: valueLabel(key, value) }), without: { ...filters, picks: withPick(filters.picks, key, left) } });
    }
  }
  for (const slug of filters.tags) pills.push({ id: `tag=${slug}`, text: slug === UNTAGGED ? t("queue.filters.untagged") : t("queue.filters.tagIs", { name: tags.find((tag) => tag.slug === slug)?.name ?? slug }), without: { ...filters, tags: filters.tags.filter((other) => other !== slug) } });
  if (filters.notes) pills.push({ id: "notes", text: t(`queue.filters.noteChoices.${filters.notes}`), without: { ...filters, notes: "" } });
  return pills;
}

export const isFiltered = (filters: LeadFilters) => toParams(filters).length > 0;
