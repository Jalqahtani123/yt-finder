import clsx from "clsx";
import { PanelLeftClose, X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { Score } from "../../components/CreatorCard";
import { KindTile } from "../../components/EntityCard";
import { lookOf } from "../../components/MapCanvas";
import { IconButton } from "../../components/ui";
import { whole } from "../../lib/format";
import { t } from "../../lib/i18n";
import type { MapPin } from "../../lib/types";

const MOST = 200;

/** The pins in view as a list. Hovering a row lights up its pin, and a pin brings its row into view. */
export function PinList({ pins, current, hovered, onLight, onPick, onClose, sheet, filters }: { pins: MapPin[]; current?: string; hovered: string | null; onLight: (ref: string | null) => void; onPick: (pin: MapPin) => void; onClose: () => void; sheet?: boolean; filters?: ReactNode }) {
  const list = useRef<HTMLUListElement>(null);
  const marked = hovered ?? current;
  useEffect(() => {
    if (!marked) return;
    const row = [...(list.current?.children ?? [])].find((node) => (node as HTMLElement).dataset.ref === marked);
    row?.scrollIntoView({ block: "nearest" });
  }, [marked]);
  return (
    <section
      aria-label={t("map.listTitle")}
      data-part="pins"
      className={clsx("flex min-h-0 flex-col overflow-hidden bg-surface", sheet ? "from-below absolute inset-x-0 bottom-0 z-[1100] max-h-[60%] rounded-t-xl shadow-overlay" : "w-(--pane) shrink-0 rounded-lg border border-line")}
    >
      <header className="flex items-center justify-between gap-2 border-b border-line py-1.5 ps-(--card-p) pe-1.5">
        <h2 className="text-base font-semibold">
          {t("map.listTitle")} <span className="ms-1 text-sm font-normal text-ink-muted tnum">{whole(pins.length)}</span>
        </h2>
        <span className="flex items-center gap-1">
          {filters}
          <IconButton label={t("map.hideList")} onClick={onClose}>
            {sheet ? <X className="size-4" /> : <PanelLeftClose className="size-4 rtl:-scale-x-100" />}
          </IconButton>
        </span>
      </header>
      {pins.length ? (
        <ul ref={list} className="scroll-slim min-h-0 flex-1 divide-y divide-line overflow-y-auto">
          {pins.slice(0, MOST).map((pin) => (
            <li key={pin.ref} data-ref={pin.ref}>
              <button
                type="button"
                aria-current={pin.ref === current}
                onClick={() => onPick(pin)}
                onPointerEnter={(event) => event.pointerType !== "touch" && onLight(pin.ref)}
                onPointerLeave={() => onLight(null)}
                onFocus={() => onLight(pin.ref)}
                onBlur={() => onLight(null)}
                className={clsx("flex min-h-12 w-full items-center gap-2.5 border-s-2 px-3 py-(--row-py) text-start focus-visible:-outline-offset-2", pin.ref === current ? "border-accent bg-sunken" : pin.ref === hovered ? "border-line-strong bg-sunken" : "border-transparent hover:bg-sunken/60")}
              >
                <KindTile type={pin.entity_type} size={28} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-base font-medium">{pin.title}</span>
                  <span className="flex items-center gap-1.5 text-xs text-ink-secondary">
                    <span aria-hidden className={`map-${lookOf(pin)} size-2 shrink-0 rounded-full bg-(--pin)`} />
                    <span className="truncate">{[t(`map.status.${lookOf(pin)}`), pin.subtitle || pin.city].filter(Boolean).join(" · ")}</span>
                  </span>
                </span>
                {pin.score !== null && <Score value={pin.score} failed={pin.status === "banned"} />}
              </button>
            </li>
          ))}
          {pins.length > MOST && <li className="px-3 py-3 text-center text-xs text-ink-muted">{t("map.limited", { count: MOST, total: whole(pins.length) })}</li>}
        </ul>
      ) : (
        <p className="p-(--card-p) text-sm text-ink-secondary">{t("map.listEmpty")}</p>
      )}
    </section>
  );
}
