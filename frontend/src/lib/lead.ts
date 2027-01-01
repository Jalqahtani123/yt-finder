import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import { REASON_CHOICES } from "./entities";
import { t } from "./i18n";
import type { Creator, Entity } from "./types";

/** A creator or anything else that was found. */
export type Lead = Creator | Entity;
export type LeadPath = "creators" | "entities";

export const isEntity = (lead: Lead): lead is Entity => "ref" in lead;
export const refOf = (lead: Lead): string => (isEntity(lead) ? lead.ref : `creator:${lead.id}`);
export const pathOf = (ref: string): LeadPath => (ref.startsWith("creator:") ? "creators" : "entities");
export const idOf = (ref: string): string => ref.split(":")[1] ?? "";

/** The same key as the review queue uses for a single result, so both show one copy. */
export const useLead = (ref: string) => useQuery({ queryKey: [pathOf(ref), "one", idOf(ref)], queryFn: () => api.get<Lead>(`/${pathOf(ref)}/${idOf(ref)}`), enabled: !!ref });

const REASONS = ["WRONG_LANGUAGE", "WRONG_REGION", "LOW_QUALITY_OR_DEAD", "WRONG_NICHE", "TOO_BIG_OR_SMALL", "NO_CONTACT_INFO", "BAD_PROMO_FIT", "CUSTOM_NOTE"] as const;
export const CREATOR_REASONS = REASONS.map((code) => ({ code, label: t(`queue.reasons.${code}`) }));
/** For a mixed selection, the reasons that make sense for all of them. */
export function reasonsForAll(refs: string[]) {
  const paths = new Set(refs.map(pathOf));
  if (paths.size < 2) return reasonsFor([...paths][0] ?? "creators");
  return CREATOR_REASONS.filter(({ code }) => REASON_CHOICES.some((other) => other.code === code));
}
export const reasonsFor = (path: LeadPath) => (path === "creators" ? CREATOR_REASONS : REASON_CHOICES);
