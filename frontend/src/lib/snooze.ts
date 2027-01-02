import { api } from "./api";
import { dateTime } from "./format";
import { t } from "./i18n";
import { isEntity, type Lead } from "./lead";
import { useUndoable } from "./undo";

export const PRESETS = ["tomorrow", "three_days", "next_monday"] as const;
export type Preset = (typeof PRESETS)[number];
interface Answer {
  until: string | null;
  timezone: string;
  before: string | null;
}

export const isSnoozed = (lead: Lead) => lead.status === "pending" && !!lead.snoozed_until && new Date(lead.snoozed_until).getTime() > Date.now();
const zoneName = (zone: string) => zone.split("/").at(-1)!.replace(/_/g, " ");

/** Out of the queue until a better moment. The server works the time out, in the morning where the lead is. */
export function useSnooze(onLeave?: (lead: Lead) => void) {
  const attempt = useUndoable("creators", "entities", "dashboard", "badges");
  const post = (lead: Lead, body: object) =>
    api.post<Answer>("/snooze", { [isEntity(lead) ? "entity_id" : "creator_id"]: lead.id, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, ...body });
  return {
    snooze: (lead: Lead, preset: Preset) => {
      let answer: Answer | undefined;
      return attempt({
        run: async () => {
          answer = await post(lead, { preset });
          onLeave?.(lead);
        },
        undo: () => post(lead, { until: answer?.before ?? null }),
        message: () => t("queue.snooze.done", { name: lead.title, when: dateTime(answer!.until!, answer!.timezone), zone: zoneName(answer!.timezone) }),
      });
    },
    wake: (lead: Lead) =>
      attempt({
        run: () => post(lead, {}),
        undo: () => post(lead, { until: lead.snoozed_until }),
        message: t("queue.snooze.woken", { name: lead.title }),
      }),
  };
}
