import clsx from "clsx";
import { useEntityType } from "../hooks/useSavedView";
import { typeName, useEntityTypes } from "../lib/entities";
import { t } from "../lib/i18n";
import type { EntityKind } from "../lib/types";

/** Chooses which kind of thing a page shows. Hidden until there is more than one. */
export function TypeSwitch({ counts = "pending", page }: { counts?: "pending" | "none"; page: "queue" | "learning" | "dashboard" }) {
  const [type, setType] = useEntityType(page);
  const { data = [] } = useEntityTypes();
  const known = data.filter((item) => item.type === "creator" || item.type === type || Object.keys(item.counts).length > 0);
  const shown = known.some((item) => item.type === type) ? known : [...known, { type, label: null, counts: {}, fields: [] }];
  if (shown.length < 2) return null;
  return (
    <div role="radiogroup" aria-label={t("entities.switch")} className="scroll-slim -mx-3 mb-4 flex gap-1.5 overflow-x-auto px-3 sm:mx-0 sm:px-0">
      {shown.map((item) => (
        <button
          key={item.type}
          type="button"
          role="radio"
          aria-checked={item.type === type}
          onClick={() => setType(item.type as EntityKind)}
          className={clsx(
            "press inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border px-3 text-sm max-md:h-11 max-md:px-4",
            item.type === type ? "border-accent bg-accent-soft font-medium text-accent" : "border-line bg-surface text-ink-secondary hover:border-line-strong hover:text-ink",
          )}
        >
          {typeName(item.type, item)}
          {counts === "pending" && !!item.counts.pending && <span className="tnum text-xs text-ink-secondary">{item.counts.pending}</span>}
        </button>
      ))}
    </div>
  );
}
