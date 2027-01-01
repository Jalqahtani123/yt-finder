import { Ellipsis, LoaderCircle } from "lucide-react";
import type { KeyboardEvent, ReactNode } from "react";
import { t } from "../lib/i18n";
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

/** What is used less often, behind one button. */
export function MoreMenu({ items, busy, up }: { items: MenuItem[]; busy?: boolean; up?: boolean }) {
  if (!items.length) return null;
  return (
    <Popover
      end
      up={up}
      label={t("plugins.actions")}
      buttonLabel={t("plugins.actions")}
      buttonClass="press inline-flex size-(--control-h) items-center justify-center rounded-md text-ink-secondary hover:bg-sunken hover:text-ink aria-expanded:bg-sunken"
      button={busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : <Ellipsis className="size-4" aria-hidden />}
      className="p-1"
    >
      {(close) => (
        <ul onKeyDown={move}>
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                className="flex min-h-9 w-full items-center gap-2.5 rounded-sm px-2.5 text-start text-base hover:bg-sunken focus-visible:-outline-offset-2 max-md:min-h-11"
                onClick={() => {
                  close();
                  item.run();
                }}
              >
                <span className="text-ink-secondary">{item.icon}</span>
                <span className="min-w-0 flex-1">{item.label}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Popover>
  );
}
