import type { Map as LeafletMap } from "leaflet";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Minus, Move, Plus } from "lucide-react";
import { useState } from "react";
import { t } from "../lib/i18n";
import { IconButton } from "./ui";

const STEPS = [
  { id: "up", icon: ArrowUp, by: [0, -1], at: "col-start-2 row-start-1" },
  { id: "left", icon: ArrowLeft, by: [-1, 0], at: "col-start-1 row-start-2" },
  { id: "right", icon: ArrowRight, by: [1, 0], at: "col-start-3 row-start-2" },
  { id: "down", icon: ArrowDown, by: [0, 1], at: "col-start-2 row-start-3" },
] as const;
const plate = "grid rounded-md border border-line bg-elevated shadow-overlay";

/** Everything dragging and the wheel can do, with single taps (WCAG 2.5.7). */
export function MapControls({ map, className }: { map: LeafletMap; className?: string }) {
  const [moving, setMoving] = useState(false);
  const step = (x: number, y: number) => {
    const size = map.getSize();
    map.panBy([x * size.x * 0.35, y * size.y * 0.35]);
  };
  return (
    <div className={`absolute end-3 z-[1000] grid justify-items-end gap-2 ${className}`}>
      {moving && (
        <div role="group" aria-label={t("map.move")} className={`pop ${plate} grid-cols-3 p-1`}>
          {STEPS.map(({ id, icon: Icon, by, at }) => (
            <IconButton key={id} label={t(`map.moves.${id}`)} className={at} onClick={() => step(by[0], by[1])}>
              <Icon className="size-4" />
            </IconButton>
          ))}
        </div>
      )}
      <div className={`${plate} divide-y divide-line`}>
        <IconButton label={t("map.zoomIn")} className="rounded-none rounded-t-md" onClick={() => map.zoomIn()}>
          <Plus className="size-4" />
        </IconButton>
        <IconButton label={t("map.zoomOut")} className="rounded-none" onClick={() => map.zoomOut()}>
          <Minus className="size-4" />
        </IconButton>
        <IconButton label={t("map.move")} aria-expanded={moving} className="rounded-none rounded-b-md" onClick={() => setMoving(!moving)}>
          <Move className="size-4" />
        </IconButton>
      </div>
    </div>
  );
}
