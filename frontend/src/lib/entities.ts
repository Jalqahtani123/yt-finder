import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";
import { useSearchParams } from "react-router";
import { api } from "./api";
import { t } from "./i18n";
import type { EntityField, EntityKind, EntityTypeInfo } from "./types";

export const KINDS: EntityKind[] = ["creator", "business", "place", "domain", "product", "person", "job", "event", "custom"];
export const ENTITY_REASONS = ["WRONG_CATEGORY", "WRONG_LOCATION", "LOW_QUALITY", "CLOSED_OR_DEAD", "TOO_BIG_OR_SMALL", "NO_CONTACT_INFO", "DUPLICATE", "CUSTOM_NOTE"] as const;

export const REASON_CHOICES = ENTITY_REASONS.map((code) => ({ code, label: t(`entities.reasons.${code}`) }));

export const useEntityTypes = () => useQuery({ queryKey: ["entities", "types"], queryFn: () => api.get<EntityTypeInfo[]>("/entities/types") });

/** The type a page is showing, kept in the address so links and the back button work. */
export function useEntityType(): [EntityKind, (next: EntityKind) => void] {
  const [params, setParams] = useSearchParams();
  const type = KINDS.find((kind) => kind === params.get("type")) ?? "creator";
  const set = useCallback((next: EntityKind) => setParams(next === "creator" ? {} : { type: next }), [setParams]);
  return [type, set];
}

/** "Places". Plugins name their own custom type. */
export const typeName = (type: EntityKind, info?: EntityTypeInfo, one = false): string =>
  (type === "custom" && info?.label?.[one ? "one" : "many"]) || t(one ? `entities.one.${type}` : `entities.many.${type}`);

export const useFields = (type: EntityKind): EntityField[] => useEntityTypes().data?.find((item) => item.type === type)?.fields ?? [];

/** "opening_hours" and "map-places-scout" as readable words, for anything without a declared label. */
export const humanize = (code: string) => code.replace(/^attr\./, "").replace(/[_-]+/g, " ").replace(/^\w/, (letter) => letter.toUpperCase());
