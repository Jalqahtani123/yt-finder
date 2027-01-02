import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api } from "./api";
import type { EntityKind } from "./types";

export interface Hit {
  kind: "creator" | "entity" | "note" | "draft";
  id: number;
  /** The lead it is, or is about. */
  ref: string;
  title: string;
  subtitle: string;
  detail: string;
  entity_type: EntityKind;
  score: number | null;
  status: string;
  /** Has a place on the map. */
  mapped: boolean;
}

/** The value once it has stopped changing for a moment. */
export function useSettled<T>(value: T, wait = 180): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), wait);
    return () => clearTimeout(timer);
  }, [value, wait]);
  return settled;
}

type Found = Record<"creators" | "entities" | "notes" | "drafts", Hit[]>;

export function useSearch(typed: string, limit: number) {
  const needle = useSettled(typed.trim());
  const query = useQuery({
    queryKey: ["search", needle, limit],
    queryFn: () => api.get<Found>(`/search?limit=${limit}&q=${encodeURIComponent(needle)}`).then((found) => [...found.creators, ...found.entities, ...found.notes, ...found.drafts]),
    enabled: !!needle,
    placeholderData: (previous) => previous,
    staleTime: 10_000,
  });
  return { needle, hits: needle ? (query.data ?? []) : [], waiting: !!typed.trim() && (needle !== typed.trim() || query.isFetching), error: query.error };
}

/** Where a result leads. */
export function hrefOf(hit: Hit): string {
  const id = hit.ref.split(":")[1];
  if (hit.kind === "draft") return `/outreach?focus=${id}`;
  const queue = `/queue?${hit.ref.startsWith("creator:") ? "" : `type=${hit.entity_type}&`}focus=${id}`;
  if (hit.kind === "note") return `${queue}&details=1`;
  return hit.mapped ? `/map?focus=${id}` : queue;
}

/** A text cut where the typed words are, for marking them. Plain pieces of text: nothing found can become markup. */
export function marked(text: string, typed: string): { text: string; hit: boolean }[] {
  const words = [...new Set(typed.toLowerCase().split(/[\s]+/).filter(Boolean))].sort((a, b) => b.length - a.length);
  if (!words.length || !text) return [{ text, hit: false }];
  const pattern = new RegExp(`(${words.map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return text.split(pattern).flatMap((part, index) => (part ? [{ text: part, hit: index % 2 === 1 }] : []));
}
