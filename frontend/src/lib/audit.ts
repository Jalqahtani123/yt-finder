import { dateTime } from "./format";
import { hasText, t, tCode } from "./i18n";
import type { AuditEntry } from "./types";

export interface Change {
  label: string;
  from: string;
  to: string;
}
export interface Story {
  text: string;
  /** What a value was, and what it became. */
  changes: Change[];
  /** One more fact, such as the reason of a rejection. */
  note?: string;
}

/** A value as a person would say it. Codes have words, a list is counted or named, and nothing is ever braces. */
function say(value: unknown): string {
  if (value === null || value === undefined || value === "") return t("audit.nothing");
  if (typeof value === "boolean") return t(value ? "audit.values.on" : "audit.values.off");
  if (Array.isArray(value)) return value.every((item) => typeof item === "string") ? value.map((item) => say(item)).join(", ") : String(value.length);
  if (typeof value === "object") return Object.entries(value).filter(([, inner]) => inner).map(([key, inner]) => `${tCode("audit.fields", key)} ${say(inner)}`).join(", ");
  const text = String(value);
  const word = `audit.values.${text}`;
  return hasText(word) ? t(word) : /^[A-Z]+(_[A-Z]+)*$/.test(text) ? tCode("queue.reasons", text) : text;
}

const WHO = ["title", "name", "text", "description", "value", "tag", "creator"];

/** What happened, in one sentence. An action without a text of its own still reads as words. */
export function describe({ action, entity_type: type, entity_id: id, detail }: AuditEntry): Story {
  const known = WHO.map((key) => detail[key]).find((value): value is string => typeof value === "string" && !!value);
  const thing = type ? tCode("audit.things", type) : "";
  const who = known ? `“${known}”` : [thing, id && (/^\d+$/.test(id) ? `#${id}` : id)].filter(Boolean).join(" ");
  const was = typeof detail.was === "object" && detail.was !== null ? (detail.was as Record<string, unknown>) : {};
  const ids = Array.isArray(detail.ids) ? detail.ids.length : 0;
  const notes = (detail.moved as Record<string, number> | undefined)?.notes ?? 0;
  const vars: Record<string, string> = { ...Object.fromEntries(Object.entries(detail).map(([key, value]) => [key, say(value)])), who, id, count: String(ids), notes: String(notes) };
  if (typeof detail.until === "string") vars.until = dateTime(detail.until);
  let key = action.replace(/\./g, "_");
  if (action === "lead.bulk") key += `_${String(detail.did).replace(/ /g, "_")}`;
  else if (action === "duplicate_merged" && notes) key += "_notes";
  else if (action === "user.update" && detail.password_changed) key += "_password";
  else if (action === "rule.update" && "status" in was) key += `_${String(detail.status)}`;
  else if (/(toggle|test)$/.test(action) && (detail.enabled === false || detail.ok === false)) key += "_off";
  const path = `audit.did.${key}`;
  const text = hasText(path) ? t(path, vars) : [tCode("audit.did", action.replace(/[._]/g, " ").trim()), who].filter(Boolean).join(": ");
  const reason = typeof detail.reason === "string" && detail.reason ? say(detail.reason) : "";
  const words = typeof detail.note === "string" ? detail.note : "";
  return {
    text: text.replace(/\s+/g, " ").trim(),
    changes: Object.entries(was).map(([name, before]) => ({ label: tCode("audit.fields", name), from: say(before), to: say(detail[name]) })),
    note: [reason, words].filter(Boolean).join(" · ") || undefined,
  };
}
