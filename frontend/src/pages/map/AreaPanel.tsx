import { Maximize, Minus, Plus, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import type { Area } from "../../components/MapCanvas";
import { ServiceNotice } from "../../components/RunDialog";
import { SchemaForm } from "../../components/SchemaForm";
import { Button, IconButton, Select } from "../../components/ui";
import { whole } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useStartRun } from "../../lib/plugins";
import type { PluginItem } from "../../lib/types";

const GEO = ["lat", "lng", "radius_m", "location"];
/** Round distances for the smaller and larger buttons, in metres. */
const STEPS = [100, 250, 500, 1000, 1500, 2500, 5000, 7500, 10_000, 15_000, 25_000, 50_000];
export const MIN_RADIUS = STEPS[0];

export const distance = (metres: number) => (metres < 1000 ? t("map.metres", { count: whole(metres) }) : t("map.kilometres", { count: (metres / 1000).toFixed(metres < 10_000 ? 1 : 0) }));

/** Where to look and for what. The circle on the map shows the same area. */
export function AreaPanel({ finders, area, onRadius, onFit, onClose }: { finders: PluginItem[]; area: Area; onRadius: (metres: number) => void; onFit: () => void; onClose: () => void }) {
  const [finderId, setFinderId] = useState(finders[0]?.id ?? "");
  const start = useStartRun(onClose);
  const finder = finders.find((item) => item.id === finderId);
  const largest = Number(finder?.input_schema?.properties.radius_m?.maximum ?? 25_000);
  const radius = Math.min(area.radius_m, largest);
  const smaller = STEPS.filter((step) => step < radius).at(-1);
  const larger = STEPS.find((step) => step > radius && step <= largest);
  return (
    <section aria-label={t("map.area")} className="rise scroll-slim absolute z-[1100] flex max-h-[calc(100%-1.5rem)] flex-col gap-(--card-gap) overflow-y-auto rounded-lg bg-elevated p-(--card-p) shadow-overlay max-md:inset-x-2 max-md:bottom-2 max-md:max-h-[62%] md:top-9 md:start-3 md:max-h-[calc(100%-3rem)] md:w-80 lg:top-3">
      <header className="flex items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">{t("map.area")}</h2>
          <p className="text-sm text-ink-secondary">{t("map.areaMoved")}</p>
        </div>
        <IconButton label={t("common.close")} className="-mt-1.5 -me-1.5" onClick={onClose}>
          <X className="size-4" />
        </IconButton>
      </header>
      {!finder ? (
        <p className="text-sm">
          {t("map.noFinder")}{" "}
          <Link to="/plugins" className="text-accent hover:underline">
            {t("map.openPlugins")}
          </Link>
        </p>
      ) : (
        <>
          <div>
            <div className="flex justify-between text-sm">
              <label htmlFor="area-radius" className="font-medium">
                {t("map.radius")}
              </label>
              <output htmlFor="area-radius" className="tnum">
                {distance(radius)}
              </output>
            </div>
            <div className="mt-1 flex items-center gap-1.5">
              <IconButton label={t("map.nearer")} disabled={!smaller} className="border border-line" onClick={() => smaller && onRadius(smaller)}>
                <Minus className="size-4" />
              </IconButton>
              {/* Squared, so small distances get as much of the slider as large ones. */}
              <input
                id="area-radius"
                type="range"
                min={Math.sqrt(MIN_RADIUS)}
                max={Math.sqrt(largest)}
                step="any"
                value={Math.sqrt(radius)}
                aria-valuetext={distance(radius)}
                className="h-6 min-w-0 flex-1 accent-(--accent) max-md:h-11"
                onChange={(event) => onRadius(Math.round(Number(event.target.value) ** 2 / 50) * 50)}
              />
              <IconButton label={t("map.farther")} disabled={!larger} className="border border-line" onClick={() => larger && onRadius(larger)}>
                <Plus className="size-4" />
              </IconButton>
            </div>
          </div>
          <Button size="sm" className="justify-self-start" icon={<Maximize className="size-3.5" />} onClick={onFit}>
            {t("map.fitView")}
          </Button>
          {finders.length > 1 && (
            <Select aria-label={t("map.finder")} value={finderId} onChange={(event) => setFinderId(event.target.value)}>
              {finders.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          )}
          <SchemaForm key={finder.id} id="area-search" schema={finder.input_schema!} hidden={GEO} onSubmit={(values) => start.mutate({ id: finder.id, trigger: "map", values: { ...values, ...area, radius_m: radius } })}>
            <Button type="submit" variant="primary" busy={start.isPending}>
              {t("map.run")}
            </Button>
            <ServiceNotice plugin={finder} />
          </SchemaForm>
        </>
      )}
    </section>
  );
}
