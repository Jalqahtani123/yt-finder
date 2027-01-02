import clsx from "clsx";
import { Plus } from "lucide-react";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "../lib/api";
import { useTags } from "../lib/facets";
import { t } from "../lib/i18n";
import { toastError } from "../lib/toast";
import type { LeadTag, Tag } from "../lib/types";
import { Badge, badgeClass, Input, pickWithKeys } from "./ui";

/** The six calm tints every theme has. */
const TONES = ["neutral", "accent", "positive", "warning", "danger", "info"] as const;

/** Choose a tag by typing a part of it, or make it on the spot. */
export function TagPicker({ onPick, taken = [] }: { onPick: (tag: LeadTag) => void; taken?: string[] }) {
  const client = useQueryClient();
  const tags = useTags();
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [tone, setTone] = useState<LeadTag["tone"]>("neutral");
  const needle = typed.trim().toLowerCase();
  const shown = tags.filter((tag) => !taken.includes(tag.slug) && tag.name.toLowerCase().includes(needle)).slice(0, 8);
  const exact = tags.some((tag) => tag.name.toLowerCase() === needle);
  const create = async () => {
    setBusy(true);
    try {
      const { tag } = await api.post<{ tag: Tag }>("/tags", { name: typed.trim(), tone });
      await client.invalidateQueries({ queryKey: ["tags"] });
      onPick(tag);
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
    }
  };
  const row = "flex min-h-9 w-full items-center gap-2 rounded-sm px-2 text-start text-base hover:bg-sunken focus-visible:-outline-offset-2 disabled:opacity-60 max-md:min-h-11";
  return (
    <div className="grid gap-1.5">
      <Input
        autoFocus
        value={typed}
        maxLength={40}
        aria-label={t("queue.tags.find")}
        placeholder={t("queue.tags.find")}
        onChange={(event) => setTyped(event.target.value)}
        onKeyDown={(event) => {
          if (event.key !== "Enter") return;
          event.preventDefault();
          if (shown.length && (exact || !needle)) onPick(shown[0]);
          else if (needle && !exact) void create();
        }}
      />
      <ul className="scroll-slim max-h-64 overflow-y-auto">
        {shown.map((tag) => (
          <li key={tag.slug}>
            <button type="button" className={row} onClick={() => onPick(tag)}>
              <Badge tone={tag.tone}>{tag.name}</Badge>
              <span className="ms-auto text-xs text-ink-muted tnum">{tag.count || ""}</span>
            </button>
          </li>
        ))}
        {needle && !exact && (
          <li>
            <button type="button" className={row} disabled={busy} onClick={() => void create()}>
              <Plus className="size-4 text-ink-secondary" aria-hidden /> {t("queue.tags.create", { name: typed.trim() })}
            </button>
          </li>
        )}
        {needle && !exact && (
          <li className="px-2 pt-1 pb-1.5">
            <div role="radiogroup" aria-label={t("queue.tags.tone")} className="flex flex-wrap gap-1" onKeyDown={(event) => pickWithKeys(event, TONES, tone, setTone)}>
              {TONES.map((id) => (
                <button key={id} type="button" role="radio" aria-checked={tone === id} tabIndex={tone === id ? 0 : -1} className={clsx("press rounded border px-0.5 py-0.5 max-md:min-h-11", tone === id ? "border-ink-secondary" : "border-transparent hover:border-line-strong")} onClick={() => setTone(id)}>
                  <span className={badgeClass(id)}>{t(`queue.tags.tones.${id}`)}</span>
                </button>
              ))}
            </div>
          </li>
        )}
        {!shown.length && !needle && <li className="px-2 py-2 text-sm text-ink-secondary">{t("queue.tags.none")}</li>}
      </ul>
    </div>
  );
}
