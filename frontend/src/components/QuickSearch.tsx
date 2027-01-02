import { Command, Search, X } from "lucide-react";
import { useId, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { useNavigate } from "react-router";
import { useFocusTrap } from "../hooks/useFocusTrap";
import { useKeys } from "../hooks/useKeys";
import { usePhone } from "../hooks/useMedia";
import { t } from "../lib/i18n";
import { hrefOf, useSearch, type Hit } from "../lib/search";
import { GROUPS, groupName, HitLine } from "./SearchResults";
import { COMMAND_KEY } from "./ShortcutSheet";
import { IconButton, Kbd } from "./ui";

/** The search field and what it finds, as one combobox: arrows move, Enter opens, Escape closes. */
function useBox(onDone: () => void) {
  const id = useId();
  const navigate = useNavigate();
  const [typed, setTyped] = useState("");
  const [index, setIndex] = useState(0);
  const { needle, hits, waiting } = useSearch(typed, 5);
  const active = Math.min(index, Math.max(0, hits.length - 1));
  const open = (hit: Hit | undefined) => {
    if (!hit) return;
    setTyped("");
    onDone();
    void navigate(hrefOf(hit));
  };
  const input = {
    value: typed,
    role: "combobox",
    "aria-expanded": !!needle,
    "aria-controls": `${id}-list`,
    "aria-autocomplete": "list" as const,
    "aria-activedescendant": hits[active] ? `${id}-${active}` : undefined,
    "aria-label": t("common.search.label"),
    placeholder: t("common.search.placeholder"),
    autoComplete: "off",
    spellCheck: false,
    onChange: (event: { target: { value: string } }) => {
      setTyped(event.target.value);
      setIndex(0);
    },
    onKeyDown: (event: KeyboardEvent) => {
      const last = hits.length - 1;
      if (event.key === "ArrowDown") setIndex(active >= last ? 0 : active + 1);
      else if (event.key === "ArrowUp") setIndex(active <= 0 ? last : active - 1);
      else if (event.key === "Enter") open(hits[active]);
      else return;
      event.preventDefault();
    },
  };
  const list = (
    <div id={`${id}-list`} role="listbox" aria-label={t("common.search.results")}>
      {GROUPS.map((kind) => {
        const own = hits.map((hit, at) => ({ hit, at })).filter(({ hit }) => hit.kind === kind);
        return own.length ? (
          <div key={kind} role="group" aria-label={groupName(kind)}>
            <p aria-hidden className="px-2.5 pt-2.5 pb-1 text-xs text-ink-muted">
              {groupName(kind)}
            </p>
            {own.map(({ hit, at }) => (
              <div key={`${hit.kind}-${hit.id}`} id={`${id}-${at}`} role="option" aria-selected={at === active} onPointerMove={() => setIndex(at)} onClick={() => open(hit)} className={`flex min-h-11 cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-1.5 ${at === active ? "bg-sunken" : ""}`}>
                <HitLine hit={hit} typed={needle} />
              </div>
            ))}
          </div>
        ) : null;
      })}
      {!hits.length && !waiting && <p className="px-3 py-6 text-center text-sm text-ink-secondary">{t("common.palette.empty", { query: needle })}</p>}
    </div>
  );
  return { typed, setTyped, needle, input, list, count: hits.length, waiting };
}

const Announce = ({ needle, count }: { needle: string; count: number }) => (
  <span role="status" className="sr-only">
    {needle && t("common.search.found", { count })}
  </span>
);

const AllCommands = ({ onClick }: { onClick: () => void }): ReactNode => (
  <button type="button" onClick={onClick} className="flex min-h-10 w-full items-center gap-2.5 border-t border-line px-4 text-sm text-ink-secondary hover:bg-sunken hover:text-ink focus-visible:-outline-offset-2 max-md:min-h-12">
    <Command className="size-4" aria-hidden /> {t("common.search.commands")}
    <span className="ms-auto max-md:hidden">
      <Kbd>{COMMAND_KEY}</Kbd>
    </span>
  </button>
);

/** On a phone the search fills the screen, so the results are not hidden by the keyboard. */
function SearchSheet({ onClose, onCommands }: { onClose: () => void; onCommands: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const { input, list, needle, count } = useBox(onClose);
  useFocusTrap(ref, true, onClose, (node) => node.querySelector("input"));
  return (
    <dialog ref={ref} aria-modal="true" aria-label={t("common.search.label")} className="m-0 h-dvh max-h-none w-full max-w-none bg-canvas p-0">
      <div className="flex h-full flex-col pt-[env(safe-area-inset-top)]">
        <div className="flex items-center gap-1 border-b border-line py-1 ps-4 pe-1">
          <Search className="size-4 shrink-0 text-ink-muted" aria-hidden />
          <input {...input} className="h-11 min-w-0 flex-1 bg-transparent px-2 text-lg outline-none placeholder:text-ink-muted" />
          <IconButton label={t("common.close")} onClick={onClose}>
            <X className="size-5" />
          </IconButton>
        </div>
        <div className="scroll-slim min-h-0 flex-1 overflow-y-auto p-1.5">{needle ? list : <p className="px-3 py-6 text-center text-sm text-ink-secondary">{t("common.search.hint")}</p>}</div>
        <div className="pb-[env(safe-area-inset-bottom)]">
          <AllCommands
            onClick={() => {
              onClose();
              onCommands();
            }}
          />
        </div>
        <Announce needle={needle} count={count} />
      </div>
    </dialog>
  );
}

function SearchField({ field, onCommands }: { field: RefObject<HTMLInputElement | null>; onCommands: () => void }) {
  const [open, setOpen] = useState(false);
  const leave = () => {
    setOpen(false);
    field.current?.blur();
  };
  const { typed, setTyped, input, list, needle, count } = useBox(leave);
  return (
    <div className="relative min-w-0 flex-1 md:max-w-96" onFocus={() => setOpen(true)} onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setOpen(false)}>
      <Search className="pointer-events-none absolute start-2.5 top-1/2 size-3.5 -translate-y-1/2 text-ink-muted" aria-hidden />
      <input
        {...input}
        ref={field}
        aria-expanded={open && !!needle}
        onKeyDown={(event) => {
          if (event.key !== "Escape") return input.onKeyDown(event);
          event.preventDefault();
          if (typed) setTyped("");
          else leave();
        }}
        className="h-8 w-full rounded-md border border-line bg-surface ps-8 pe-16 text-sm text-ink transition-colors placeholder:text-ink-muted hover:border-line-strong"
      />
      <button type="button" title={t("common.palette.title")} onClick={onCommands} className="absolute end-1.5 top-1/2 inline-flex min-h-6 -translate-y-1/2 items-center rounded">
        <span className="sr-only">{t("common.palette.title")} </span>
        <Kbd>{COMMAND_KEY}</Kbd>
      </button>
      {open && needle && (
        <div className="pop absolute inset-x-0 top-full z-30 mt-1.5 w-[min(34rem,90vw)] overflow-hidden rounded-lg bg-elevated shadow-overlay">
          <div className="scroll-slim max-h-[min(70dvh,30rem)] overflow-y-auto p-1.5">{list}</div>
          <AllCommands onClick={onCommands} />
        </div>
      )}
      <Announce needle={open ? needle : ""} count={count} />
    </div>
  );
}

/** Finds a lead, a note or a draft from anywhere. */
export function QuickSearch({ onCommands }: { onCommands: () => void }) {
  const phone = usePhone();
  const field = useRef<HTMLInputElement>(null);
  const [sheet, setSheet] = useState(false);
  useKeys((event) => {
    if (event.key !== "/") return false;
    if (phone) setSheet(true);
    else field.current?.focus();
    return true;
  });
  if (!phone) return <SearchField field={field} onCommands={onCommands} />;
  return (
    <>
      <IconButton label={t("common.search.label")} aria-haspopup="dialog" onClick={() => setSheet(true)}>
        <Search className="size-5" />
      </IconButton>
      {sheet && <SearchSheet onClose={() => setSheet(false)} onCommands={onCommands} />}
    </>
  );
}
