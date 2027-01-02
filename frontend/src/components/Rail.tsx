import clsx from "clsx";
import { useEffect, useRef, type ReactNode } from "react";
import type { Checked, useSelection } from "../hooks/useSelection";
import { whole } from "../lib/format";
import { t } from "../lib/i18n";
import { Score } from "./CreatorCard";

/** A checkbox that can also say "some of them". Shift goes along, for marking a stretch of rows. */
export function Tick({ checked, label, onToggle, className }: { checked: Checked; label: string; onToggle: (shift: boolean) => void; className?: string }) {
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (box.current) box.current.indeterminate = checked === "mixed";
  }, [checked]);
  return (
    <label className={clsx("flex min-h-6 min-w-6 shrink-0 cursor-pointer items-center justify-center max-md:size-11", className)}>
      <input ref={box} type="checkbox" aria-label={label} checked={checked === true} onChange={() => {}} onClick={(event) => onToggle(event.shiftKey)} className="size-4.5 cursor-pointer" />
    </label>
  );
}

export interface RailItem {
  id: number;
  title: string;
  note: string;
  score: number;
  failed?: boolean;
  icon: ReactNode;
  /** Small signs at the end of the second line, such as for a note. */
  marks?: ReactNode;
}

interface Props {
  items: RailItem[];
  total: number;
  current?: number;
  onPick: (id: number) => void;
  selection?: ReturnType<typeof useSelection<number>>;
  /** On a phone a tap on a row marks it instead of opening it. */
  marking?: boolean;
  actions?: ReactNode;
  className?: string;
}

/** The list beside the card. */
export function Rail({ items, total, current, onPick, selection, marking, actions, className }: Props) {
  const active = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    void active.current?.scrollIntoView({ block: "nearest" });
  }, [current]);
  const boxes = selection && (marking ? "flex" : "max-md:hidden");
  return (
    <div className={clsx("flex flex-col overflow-hidden rounded-lg border border-line bg-surface lg:sticky lg:top-18 lg:max-h-[calc(100dvh-6rem)]", className)}>
      <div className="flex min-h-10 items-center gap-2.5 border-b border-line ps-3 pe-1.5 text-sm text-ink-secondary">
        {boxes && <Tick checked={selection.all} label={t("queue.select.all")} onToggle={selection.toggleAll} className={clsx(boxes, "max-md:-ms-3")} />}
        <span className="tnum">{selection?.ids.length ? t("queue.select.count", { count: whole(selection.ids.length) }) : t("queue.select.shown", { count: whole(items.length), total: whole(total) })}</span>
        <span className="ms-auto flex items-center">{actions}</span>
      </div>
      <ul className="scroll-slim min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {items.map((item) => {
          const isCurrent = item.id === current;
          return (
            <li key={item.id} className={clsx("flex items-stretch select-none", isCurrent ? "bg-sunken" : "hover:bg-sunken/60")}>
              {boxes && <Tick checked={selection.has(item.id)} label={t("queue.select.one", { name: item.title })} onToggle={(shift) => selection.toggle(item.id, shift)} className={clsx(boxes, "self-center ps-3 max-md:ps-0")} />}
              <button
                ref={isCurrent ? active : undefined}
                type="button"
                aria-current={isCurrent}
                onClick={() => (marking && selection ? selection.toggle(item.id) : onPick(item.id))}
                className={clsx("flex min-w-0 flex-1 items-center gap-3 py-2.5 pe-3 text-start focus-visible:-outline-offset-2", boxes && !marking ? "ps-3 md:ps-2.5" : marking ? "ps-0" : "ps-3")}
              >
                {item.icon}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-base font-medium">{item.title}</span>
                  <span className="flex items-center gap-1.5 text-xs text-ink-secondary">
                    <span className="truncate">{item.note}</span>
                    {item.marks}
                  </span>
                </span>
                <Score value={item.score} failed={item.failed} />
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
