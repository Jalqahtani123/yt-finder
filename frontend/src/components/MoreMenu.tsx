import { Ellipsis, LoaderCircle } from "lucide-react";
import { useState, type KeyboardEvent, type ReactNode } from "react";
import { usePhone } from "../hooks/useMedia";
import { t } from "../lib/i18n";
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

/** What is used less often, behind one button: a small menu beside it, or a sheet on a phone. */
export function MoreMenu({ items, busy, up, label = t("plugins.actions"), button, className }: { items: MenuItem[]; busy?: boolean; up?: boolean; label?: string; button?: ReactNode; className?: string }) {
  const phone = usePhone();
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  const look = className ?? "press inline-flex size-(--control-h) items-center justify-center rounded-md text-ink-secondary hover:bg-sunken hover:text-ink aria-expanded:bg-sunken";
  const face = busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : (button ?? <Ellipsis className="size-4" aria-hidden />);
  if (!phone)
    return (
      <Popover end up={up} label={label} buttonLabel={label} buttonClass={look} button={face} className="p-1">
        {(close) => <List items={items} close={close} />}
      </Popover>
    );
  const close = () => setOpen(false);
  return (
    <>
      <button type="button" aria-label={label} aria-haspopup="dialog" onClick={() => setOpen(true)} className={look}>
        {face}
      </button>
      {open && (
        <BottomSheet title={label} onClose={close}>
          <List items={items} close={close} />
        </BottomSheet>
      )}
    </>
  );
}
