import { Plus, X } from "lucide-react";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { isEntity, type Lead } from "../lib/lead";
import { useLocked } from "../lib/locked";
import type { LeadTag } from "../lib/types";
import { useUndoable } from "../lib/undo";
import { Needs } from "./Needs";
import { Popover } from "./Popover";
import { TagPicker } from "./TagPicker";
import { Badge, badgeClass } from "./ui";

/** The tags of a lead, to read. */
export const TagBadges = ({ tags }: { tags: LeadTag[] }) => tags.map((tag) => <Badge key={tag.slug} tone={tag.tone}>{tag.name}</Badge>);

/** The tags of a lead, each with a way to take it off, and a field to add one or make a new one. */
export function LeadTags({ lead }: { lead: Lead }) {
  const attempt = useUndoable("creators", "entities", "tags", "outreach");
  const send = (action: "put" | "drop", tag: LeadTag) => () => api.post(`/tags/${action}`, { [isEntity(lead) ? "entity_id" : "creator_id"]: lead.id, slug: tag.slug });
  const add = (tag: LeadTag) => void attempt({ run: send("put", tag), undo: send("drop", tag), message: t("queue.tags.added", { tag: tag.name }) });
  const drop = (tag: LeadTag) => void attempt({ run: send("drop", tag), undo: send("put", tag), message: t("queue.tags.dropped", { tag: tag.name }) });
  return (
    <Needs role="REVIEWER">
      <ul aria-label={t("queue.filters.tags")} className="mt-1.5 flex flex-wrap items-center gap-1.5">
        {lead.tags.map((tag) => (
          <li key={tag.slug} className="inline-flex max-w-full">
            <span className={badgeClass(tag.tone)}>
              <span className="truncate">{tag.name}</span>
              <Drop tag={tag} onDrop={() => drop(tag)} />
            </span>
          </li>
        ))}
        <li>
          <Popover
            label={t("queue.tags.add")}
            buttonClass="press inline-flex min-h-6 items-center gap-1 rounded px-1.5 text-xs font-medium text-ink-secondary hover:bg-sunken hover:text-ink aria-disabled:opacity-50 max-md:min-h-11 max-md:px-2.5"
            button={
              <>
                <Plus className="size-3.5" aria-hidden /> {t("queue.tags.add")}
              </>
            }
          >
            {(close) => (
              <TagPicker
                taken={lead.tags.map((tag) => tag.slug)}
                onPick={(tag) => {
                  close();
                  add(tag);
                }}
              />
            )}
          </Popover>
        </li>
      </ul>
    </Needs>
  );
}

function Drop({ tag, onDrop }: { tag: LeadTag; onDrop: () => void }) {
  if (useLocked()) return null;
  return (
    <button type="button" aria-label={t("queue.tags.drop", { tag: tag.name })} className="hit -me-1 inline-grid size-4 place-items-center rounded-sm align-middle hover:bg-surface/60" onClick={onDrop}>
      <X className="size-3" aria-hidden />
    </button>
  );
}
