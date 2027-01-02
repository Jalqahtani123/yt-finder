import clsx from "clsx";
import { Ellipsis, LoaderCircle } from "lucide-react";
import { useState, type KeyboardEvent, type ReactNode } from "react";
import { usePhone } from "../hooks/useMedia";
import { t } from "../lib/i18n";
import { useLocked } from "../lib/locked";
import { toast } from "../lib/toast";
import { BottomSheet } from "./BottomSheet";
import { Popover } from "./Popover";

export interface MenuItem {
  id: string;
  label: string;
  icon?: ReactNode;
  run: () => void;
}

function move(event: KeyboardEvent<HTMLElement>) {
  const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
  if (!step) return;
  event.preventDefault();
  const all = [...event.currentTarget.querySelectorAll<HTMLElement>("button")];
  const at = all.indexOf(document.activeElement as HTMLElement);
  all[(at + step + all.length) % all.length]?.focus();
}

const List = ({ items, close }: { items: MenuItem[]; close: () => void }) => (
  <ul onKeyDown={move}>
    {items.map((item) => (
      <li key={item.id}>
        <button
          type="button"
          className="flex min-h-9 w-full items-center gap-2.5 rounded-sm px-2.5 text-start text-base hover:bg-sunken focus-visible:-outline-offset-2 max-md:min-h-12"
          onClick={() => {
            close();
            item.run();
          }}
        >
          {item.icon && <span className="text-ink-secondary">{item.icon}</span>}
          <span className="min-w-0 flex-1">{item.label}</span>
        </button>
      </li>
    ))}
  </ul>
);

interface Props {
  items: MenuItem[];
  busy?: boolean;
  up?: boolean;
  /** Starts where the button starts, for a button at the start of its row. */
  start?: boolean;
  label?: string;
  button?: ReactNode;
  className?: string;
  id?: string;
  disabled?: boolean;
  /** Takes the room there is beside other buttons. */
  wide?: boolean;
  /** The button says in words what it is, so it needs no other name. */
  worded?: boolean;
  /** One line under the choices. */
  note?: string;
}

/** What is used less often, behind one button: a small menu beside it, or a sheet on a phone. */
export function MoreMenu({ items, busy, up, start, label = t("plugins.actions"), button, className, id, disabled, wide, worded, note }: Props) {
  const phone = usePhone();
  const locked = useLocked();
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  const look = className ?? "press inline-flex size-(--control-h) items-center justify-center rounded-md text-ink-secondary hover:bg-sunken hover:text-ink aria-expanded:bg-sunken";
  const face = busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : (button ?? <Ellipsis className="size-4" aria-hidden />);
  if (!phone)
    return (
      <Popover id={id} disabled={disabled} wide={wide} end={!start} up={up} label={label} buttonLabel={worded ? undefined : label} buttonClass={look} button={face} className="p-1">
        {(close) => (
          <>
            <List items={items} close={close} />
            {note && <p className="border-t border-line px-2.5 pt-2 pb-1 text-xs text-ink-secondary">{note}</p>}
          </>
        )}
      </Popover>
    );
  const close = () => setOpen(false);
  return (
    <>
      <button id={id} type="button" disabled={disabled} aria-disabled={!!locked || undefined} title={locked ?? undefined} aria-label={worded ? undefined : label} aria-haspopup="dialog" onClick={() => (locked ? toast(locked, "info") : setOpen(true))} className={clsx(look, wide && "flex-1")}>
        {face}
      </button>
      {open && (
        <BottomSheet title={label} onClose={close}>
          <List items={items} close={close} />
          {note && <p className="px-2.5 pt-2 text-sm text-ink-secondary">{note}</p>}
        </BottomSheet>
      )}
    </>
  );
}
