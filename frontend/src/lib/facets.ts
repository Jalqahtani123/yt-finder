import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { humanize, useFields } from "./entities";
import { isMulti, valueLabel, type Facet } from "./filters";
import { tCode } from "./i18n";
import type { EntityKind, Tag } from "./types";

type Values = Record<string, { value: string; count: number }[]>;
/** What people look for first comes first. */
const ORDER = ["platform", "integrity", "attr.category", "city", "country", "source"];
const rank = (key: string) => (ORDER.includes(key) ? ORDER.indexOf(key) : key.startsWith("attr.") ? 2 : ORDER.length);

/** The values a list can be narrowed by, counted in the list that is open. */
export function useFacets(type: EntityKind, status: string): Facet[] {
  const fields = useFields(type);
  const creators = type === "creator";
  const { data } = useQuery({
    queryKey: [creators ? "creators" : "entities", "facets", type, status],
    queryFn: () => api.get<Values>(creators ? `/creators/facets?status=${status}` : `/entities/facets?type=${type}&status=${status}`),
    placeholderData: (previous) => previous,
  });
  const name = (key: string) => (key.startsWith("attr.") ? (fields.find((field) => `attr.${field.key}` === key)?.label ?? humanize(key)) : tCode("queue.filters", key));
  return Object.entries(data ?? {})
    .sort(([a], [b]) => rank(a) - rank(b))
    .map(([key, options]) => ({ key, label: name(key), multi: isMulti(key), options: options.map((option) => ({ ...option, label: valueLabel(key, option.value) })) }));
}

export const useTags = (): Tag[] => useQuery({ queryKey: ["tags"], queryFn: () => api.get<{ tags: Tag[] }>("/tags"), staleTime: 30_000 }).data?.tags ?? NONE;
const NONE: Tag[] = [];
