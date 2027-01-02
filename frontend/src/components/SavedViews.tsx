import clsx from "clsx";
import { Bookmark, X } from "lucide-react";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { fromParams, isFiltered } from "../lib/filters";
import { t } from "../lib/i18n";
import { useLocked } from "../lib/locked";
import { MAX_VIEWS, useSavedViews, viewQuery } from "../lib/savedViews";
import { toastError } from "../lib/toast";
import type { SavedView } from "../lib/types";
import { Needs } from "./Needs";
import { Popover } from "./Popover";
import { Button, Field, Input } from "./ui";

const PILL = "press inline-flex h-8 items-center gap-1.5 text-sm max-md:h-11";

function SaveForm({ taken, onSave, close }: { taken: string[]; onSave: (name: string) => Promise<void>; close: () => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const wanted = name.trim();
  const twice = taken.includes(wanted.toLowerCase());
  const save = async () => {
    setBusy(true);
    try {
      await onSave(wanted);
      close();
    } catch (error) {
      toastError(error);
      setBusy(false);
    }
  };
  return (
    <form
      className="grid gap-2 p-1"
      onSubmit={(event) => {
        event.preventDefault();
        if (wanted && !twice) void save();
      }}
    >
      <Field label={t("queue.views.name")} help={t("queue.views.help")} error={twice ? t("queue.views.twice") : undefined}>
        {(id) => <Input id={id} value={name} maxLength={40} placeholder={t("queue.views.example")} autoComplete="off" onChange={(event) => setName(event.target.value)} />}
      </Field>
      <Button type="submit" variant="primary" size="sm" className="justify-self-start" busy={busy} disabled={!wanted || twice}>
        {t("queue.views.save")}
      </Button>
    </form>
  );
}

const open = (view: SavedView) => viewQuery(new URLSearchParams(view.query));

/** Saved views as quiet pills. The one that is open is marked. */
export function SavedViews() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { views, remove } = useSavedViews();
  const now = viewQuery(params);
  if (!views.length) return null;
  return (
    <div role="group" aria-label={t("queue.views.title")} className="mt-3 flex flex-wrap items-center gap-1.5">
      {views.map((view) => {
        const active = open(view) === now;
        return (
          <span key={view.id} className={clsx("inline-flex max-w-full items-center rounded-full border", active ? "border-accent bg-accent-soft text-accent" : "border-line bg-surface text-ink-secondary hover:border-line-strong hover:text-ink")}>
            <button type="button" aria-pressed={active} className={clsx(PILL, "min-w-0 rounded-s-full ps-3 pe-1 font-medium")} onClick={() => void navigate({ search: view.query })}>
              <span className="truncate">{view.name}</span>
            </button>
            <Needs role="REVIEWER">
              <Remove name={view.name} onRemove={() => void remove(view)} />
            </Needs>
          </span>
        );
      })}
    </div>
  );
}

/** Stands beside the filters, and only while they show something that is not saved yet. */
export function SaveView() {
  const [params] = useSearchParams();
  const { views, add } = useSavedViews();
  const now = viewQuery(params);
  if (!isFiltered(fromParams(params)) && !params.has("sort") && !params.has("reverse")) return null;
  if (views.some((view) => open(view) === now)) return null;
  if (views.length >= MAX_VIEWS) return <span className="text-sm text-ink-muted">{t("queue.views.full", { count: MAX_VIEWS })}</span>;
  return (
    <Needs role="REVIEWER">
      <Popover
        label={t("queue.views.saveThis")}
        className="w-72"
        buttonClass={clsx(PILL, "rounded-full px-3 text-ink-secondary hover:bg-sunken hover:text-ink aria-disabled:opacity-50")}
        button={
          <>
            <Bookmark className="size-3.5" aria-hidden /> {t("queue.views.saveThis")}
          </>
        }
      >
        {(close) => <SaveForm taken={views.map((view) => view.name.toLowerCase())} onSave={(name) => add(name, now)} close={close} />}
      </Popover>
    </Needs>
  );
}

function Remove({ name, onRemove }: { name: string; onRemove: () => void }) {
  const locked = useLocked();
  if (locked) return <span className="w-2" />; // a view-only account has the views, not the list of them
  return (
    <button type="button" aria-label={t("queue.views.remove", { name })} title={t("queue.views.remove", { name })} className="press grid h-8 w-7 place-items-center rounded-e-full text-ink-muted hover:text-ink max-md:h-11 max-md:w-11" onClick={onRemove}>
      <X className="size-3.5" aria-hidden />
    </button>
  );
}
