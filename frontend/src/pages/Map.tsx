import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import type { Map as LeafletMap } from "leaflet";
import { AppWindow, Check, Crosshair, ExternalLink, ListChecks, LoaderCircle, Maximize, Send, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { EntityContacts, EntityFacts, KindTile, placeLine } from "../components/EntityCard";
import { Score } from "../components/CreatorCard";
import { lookOf, MapCanvas, type Area, type PinLook } from "../components/MapCanvas";
import { MapControls } from "../components/MapControls";
import { PluginActions } from "../components/PluginActions";
import { RejectModal } from "../components/review";
import { ServiceNotice } from "../components/RunDialog";
import { SchemaForm } from "../components/SchemaForm";
import { LoadError } from "../components/Empty";
import { Badge, Button, IconButton, Input, PageSkeleton, Select, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useSetCurrent } from "../lib/current";
import { humanize, REASON_CHOICES, typeName, useEntityTypes } from "../lib/entities";
import { onServerEvent } from "../lib/events";
import { ago, whole } from "../lib/format";
import { t } from "../lib/i18n";
import { canRun, isActive, usePlugins, useRuns, useStartRun } from "../lib/plugins";
import { useDraft, useReview } from "../lib/review";
import { useCan } from "../lib/session";
import type { Entity, EntityKind, MapPin, PluginItem, PluginRun } from "../lib/types";

const LEGEND: PinLook[] = ["pending", "shortlisted", "approved", "contacted", "rejected"];
const PIN_TONE = { pending: "warning", shortlisted: "info", approved: "positive", contacted: "accent", rejected: "danger", scanning: "info" } as const;
const GEO = ["lat", "lng", "radius_m", "location"];
const NO_PINS: MapPin[] = [];
const NO_AREAS: Area[] = [];
const MIN_RADIUS = 100;
const distance = (metres: number) => (metres < 1000 ? t("map.metres", { count: whole(metres) }) : t("map.kilometres", { count: (metres / 1000).toFixed(metres < 10_000 ? 1 : 0) }));

interface PinList {
  items: MapPin[];
  total: number;
}

/** Pins as the server reports them: blue while a find is being scored, then its real colour. */
function useLivePins(queryKey: unknown[]) {
  const client = useQueryClient();
  const [checking, setChecking] = useState<ReadonlyMap<string, MapPin>>(new Map());
  const [fresh, setFresh] = useState<ReadonlySet<string>>(new Set());
  const key = JSON.stringify(queryKey);
  useEffect(() => {
    const drop = (ref: string) => setChecking((old) => new Map([...old].filter(([name]) => name !== ref)));
    const stops = [
      onServerEvent<MapPin>("entity.scanning", (pin) => {
        if (pin.lat === null || pin.lng === null) return;
        setFresh((old) => new Set(old).add(pin.ref));
        setChecking((old) => new Map(old).set(pin.ref, pin));
      }),
      onServerEvent<Omit<MapPin, "subtitle"> & { was: string }>("entity.found", ({ was, ...pin }) => {
        drop(was);
        if (pin.lat === null || pin.lng === null || pin.status === "filtered") return;
        setFresh((old) => new Set(old).add(pin.ref));
        client.setQueryData<PinList>(JSON.parse(key) as unknown[], (old) => old && { items: [...old.items.filter((item) => item.ref !== pin.ref), { subtitle: "", ...pin }], total: old.total + 1 });
      }),
      onServerEvent<PluginRun>("plugin.run", (run) => !isActive(run) && setChecking(new Map())),
    ];
    return () => stops.forEach((stop) => stop());
  }, [client, key]);
  return { checking, fresh };
}

function AreaPanel({ finders, area, onRadius, onFit, onClose }: { finders: PluginItem[]; area: Area | null; onRadius: (metres: number) => void; onFit: () => void; onClose: () => void }) {
  const [finderId, setFinderId] = useState(finders[0]?.id ?? "");
  const start = useStartRun(onClose);
  const finder = finders.find((item) => item.id === finderId);
  const limits = finder?.input_schema?.properties.radius_m;
  const largest = limits?.maximum ?? 25_000;
  const radius = area?.radius_m ?? limits?.default ?? 1500;
  return (
    <section aria-label={t("map.area")} className="rise scroll-slim absolute z-[1100] flex max-h-[calc(100%-1.5rem)] flex-col gap-(--card-gap) overflow-y-auto rounded-lg border border-line bg-elevated p-(--card-p) shadow-pop max-sm:inset-x-2 max-sm:bottom-2 max-sm:max-h-[62%] sm:top-3 sm:start-3 sm:w-80">
      <header className="flex items-start justify-between gap-2">
        <div>
          <h2 className="font-semibold">{t("map.area")}</h2>
          <p className="text-sm text-ink-secondary">{t(area ? "map.areaMoved" : "map.areaHelp")}</p>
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
          <label className="grid gap-1.5 text-sm font-medium">
            <span className="flex justify-between">
              {t("map.radius")} <span className="tnum font-normal">{distance(Number(radius))}</span>
            </span>
            {/* Squared, so small distances get as much of the slider as large ones. */}
            <input
              type="range"
              min={Math.sqrt(MIN_RADIUS)}
              max={Math.sqrt(largest)}
              step="any"
              value={Math.sqrt(Number(radius))}
              className="accent-(--accent)"
              onChange={(event) => onRadius(Math.round(Number(event.target.value) ** 2 / 50) * 50)}
            />
          </label>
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
          <SchemaForm key={finder.id} id="area-search" schema={finder.input_schema!} hidden={GEO} onSubmit={(values) => area && start.mutate({ id: finder.id, trigger: "map", values: { ...values, ...area } })}>
            <Button type="submit" variant="primary" busy={start.isPending} disabled={!area}>
              {t("map.run")}
            </Button>
            <ServiceNotice plugin={finder} />
          </SchemaForm>
        </>
      )}
    </section>
  );
}

function Drawer({ pin, onClose }: { pin: MapPin; onClose: () => void }) {
  const navigate = useNavigate();
  const canReview = useCan("REVIEWER");
  const checking = pin.status === "scanning";
  const { data: entity, error, refetch } = useQuery({ queryKey: ["entities", "one", String(pin.id)], queryFn: () => api.get<Entity>(`/entities/${pin.id}`), enabled: !checking });
  const { decide, undo } = useReview<Entity>("entities");
  const draft = useDraft();
  const [rejecting, setRejecting] = useState(false);
  const panel = useRef<HTMLElement>(null);
  useSetCurrent(entity?.ref, entity?.title, entity?.entity_type);
  useEffect(() => panel.current?.focus({ preventScroll: true }), [pin.ref]);
  const open = entity && ["pending", "skipped", "filtered"].includes(entity.status);
  return (
    <aside
      ref={panel}
      tabIndex={-1}
      aria-label={pin.title}
      onKeyDown={(event) => event.key === "Escape" && onClose()}
      className="map-drawer absolute z-[1200] flex flex-col overflow-hidden border-line bg-elevated shadow-pop outline-none max-sm:inset-x-0 max-sm:bottom-0 max-sm:max-h-[72%] max-sm:rounded-t-xl max-sm:border-t sm:inset-y-0 sm:end-0 sm:w-96 sm:border-s"
    >
      <header className="flex items-start gap-3 border-b border-line p-(--card-p)">
        <KindTile type={pin.entity_type} size={40} />
        <div className="min-w-0 flex-1">
          <h2 className="leading-tight font-semibold break-words">{pin.title}</h2>
          <p className="text-sm text-ink-secondary">{entity ? [entity.subtitle, placeLine(entity)].filter(Boolean).join(" · ") : pin.subtitle}</p>
          <p className="mt-1.5 flex flex-wrap gap-1.5">
            <Badge tone={PIN_TONE[lookOf(pin)]}>{t(`map.status.${lookOf(pin)}`)}</Badge>
          </p>
        </div>
        {entity && <Score value={entity.ai_score} large />}
        <IconButton label={t("map.close")} className="-mt-2 -me-2" onClick={onClose}>
          <X className="size-4" />
        </IconButton>
      </header>
      <div className="scroll-slim @container min-h-0 flex-1 overflow-y-auto">
        {checking ? (
          <p className="flex items-center gap-2.5 p-(--card-p) text-ink-secondary">
            <LoaderCircle className="size-4 animate-spin text-accent" aria-hidden /> {t("map.checking")}
          </p>
        ) : error ? (
          <LoadError error={error} retry={() => void refetch()} />
        ) : !entity ? (
          <div className="grid gap-3 p-(--card-p)">
            <Skeleton className="h-16" />
            <Skeleton className="h-32" />
          </div>
        ) : (
          <>
            {entity.ai_reason && (
              <div className="border-b border-line row">
                <h3 className="mb-0.5 text-sm font-semibold">{t("entities.why")}</h3>
                <p>{entity.ai_reason}</p>
              </div>
            )}
            <EntityFacts entity={entity} />
            <div className="p-(--card-p)">
              <h3 className="mb-2 text-sm font-semibold">{t("queue.contact")}</h3>
              <EntityContacts entity={entity} />
              <p className="mt-3 text-sm text-ink-muted">{t("entities.foundBy", { source: humanize(entity.source_plugin), when: ago(entity.discovered_at) })}</p>
              <div className="mt-3 -ms-2.5 flex flex-wrap gap-1">
                {entity.url && canReview && (
                  <Button size="sm" variant="ghost" icon={<AppWindow className="size-4" />} onClick={() => void navigate(`/browser?entity=${entity.id}`)}>
                    {t("queue.check")}
                  </Button>
                )}
                {entity.url && (
                  <Button size="sm" variant="ghost" icon={<ExternalLink className="size-4" />} onClick={() => window.open(entity.url, "_blank", "noopener")}>
                    {t("entities.open")}
                  </Button>
                )}
                <Button size="sm" variant="ghost" icon={<ListChecks className="size-4" />} onClick={() => void navigate(`/queue?type=${entity.entity_type}&entity=${entity.id}`)}>
                  {t("map.openCard")}
                </Button>
                <PluginActions subject={entity.ref} type={entity.entity_type} />
              </div>
            </div>
          </>
        )}
      </div>
      {entity && canReview && (
        <footer className="flex flex-wrap gap-2 border-t border-line p-3">
          {open ? (
            <>
              <Button variant="positive" className="flex-1" icon={<Check className="size-4" />} disabled={decide.isPending} onClick={() => decide.mutate({ item: entity, action: "approve" })}>
                {t("queue.approve")}
              </Button>
              <Button variant="danger" className="flex-1" icon={<X className="size-4" />} disabled={decide.isPending} onClick={() => setRejecting(true)}>
                {t("queue.reject")}
              </Button>
            </>
          ) : (
            <>
              {entity.status === "approved" && (
                <Button variant="primary" className="flex-1" icon={<Send className="size-4" />} busy={draft.isPending} onClick={() => (entity.contact_id ? void navigate(`/outreach?creator=${entity.contact_id}`) : draft.mutate(entity))}>
                  {t(entity.contact_id ? "entities.openOutreach" : "entities.outreach")}
                </Button>
              )}
              <Button className="flex-1" icon={<Undo2 className="size-4" />} busy={undo.isPending} onClick={() => undo.mutate(entity)}>
                {t("queue.undo")}
              </Button>
            </>
          )}
        </footer>
      )}
      {rejecting && entity && (
        <RejectModal
          name={entity.title}
          reasons={REASON_CHOICES}
          onClose={() => setRejecting(false)}
          onSubmit={(rejection) => {
            decide.mutate({ item: entity, ...rejection });
            setRejecting(false);
          }}
        />
      )}
    </aside>
  );
}

export default function WorldMap() {
  const canReview = useCan("REVIEWER");
  const [params, setParams] = useSearchParams();
  const [type, setType] = useState<EntityKind | "">("");
  const [search, setSearch] = useState("");
  const [hidden, setHidden] = useState<ReadonlySet<PinLook>>(new Set());
  const [picking, setPicking] = useState(false);
  const [area, setArea] = useState<Area | null>(null);
  const [selected, setSelected] = useState<MapPin | null>(null);
  const [view, setView] = useState<LeafletMap | null>(null);
  const plugins = usePlugins().data;
  const types = useEntityTypes().data ?? [];
  const runs = useRuns().data;
  const queryKey = ["entities", "map", type, search];
  const { data, error, refetch } = useQuery({ queryKey, queryFn: () => api.get<PinList>(`/entities/map?type=${type}&search=${encodeURIComponent(search)}`), placeholderData: (previous) => previous });
  const { checking, fresh } = useLivePins(queryKey);
  const focusId = Number(params.get("focus")) || 0;
  const items = data?.items ?? NO_PINS;
  const focus = items.find((pin) => pin.id === focusId);

  const pins = useMemo(() => [...items, ...checking.values()].filter((pin) => !hidden.has(lookOf(pin))), [items, checking, hidden]);
  const counts = useMemo(() => {
    const result: Record<PinLook, number> = { pending: 0, shortlisted: 0, approved: 0, contacted: 0, rejected: 0, scanning: checking.size };
    for (const pin of items) result[lookOf(pin)] += 1;
    return result;
  }, [items, checking]);
  const active = useMemo(() => (runs ?? []).filter((run) => isActive(run) && run.area), [runs]);
  const scanning = useMemo(() => (active.length ? active.map((run) => run.area!) : NO_AREAS), [active]);
  // After a decision the list holds the pin's new status, so the drawer follows it.
  const shown = selected && (items.find((pin) => pin.ref === selected.ref) ?? checking.get(selected.ref) ?? selected);
  const current = shown ?? (focus && params.has("focus") ? focus : null);
  const finders = (plugins?.items ?? []).filter((plugin) => canRun(plugin) && plugin.capabilities.includes("geo_plot"));
  const mapped = types.filter((item) => item.type !== "creator" && Object.keys(item.counts).length > 0);

  // Keep the chosen pin in sight: the drawer covers the right side, or the lower part of a phone's screen.
  const at = current && `${current.lat},${current.lng}`;
  useEffect(() => {
    if (!view || !at) return;
    const { x: width, y: height } = view.getSize();
    const wide = window.innerWidth >= 640;
    view.panInside(at.split(",").map(Number) as [number, number], { paddingTopLeft: [40, 60], paddingBottomRight: wide ? [Math.min(424, width - 80), 40] : [40, height * 0.72 + 20] });
  }, [view, at]);

  const close = () => {
    setSelected(null);
    if (params.has("focus")) setParams({}, { replace: true });
  };
  const place = useCallback((centre: { lat: number; lng: number }) => setArea((old) => ({ lat: Number(centre.lat.toFixed(6)), lng: Number(centre.lng.toFixed(6)), radius_m: old?.radius_m ?? 1500 })), []);
  const fit = () => {
    if (!view) return;
    const bounds = view.getBounds();
    const centre = bounds.getCenter();
    const reach = Math.min(centre.distanceTo([bounds.getNorth(), centre.lng]), centre.distanceTo([centre.lat, bounds.getEast()]));
    setArea({ lat: Number(centre.lat.toFixed(6)), lng: Number(centre.lng.toFixed(6)), radius_m: Math.round(Math.min(25_000, Math.max(MIN_RADIUS, reach * 0.96)) / 50) * 50 });
  };
  const tiles = useMemo(() => ({ url: plugins?.map.tile_url ?? "", attribution: plugins?.map.attribution ?? "" }), [plugins?.map.tile_url, plugins?.map.attribution]);

  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data || !plugins) return <PageSkeleton />;
  return (
    <div className="flex h-[calc(100dvh-3.25rem-1.25rem-6rem)] min-h-96 flex-col gap-3 lg:h-[calc(100dvh-3.25rem-1.25rem-1.25rem)] lg:-mb-5">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="me-2 text-2xl font-semibold tracking-tight max-sm:sr-only">{t("map.title")}</h1>
        {mapped.length > 1 && (
          <Select aria-label={t("entities.switch")} className="w-36 max-sm:min-w-0 max-sm:flex-1" value={type} onChange={(event) => setType(event.target.value as EntityKind | "")}>
            <option value="">{t("map.types")}</option>
            {mapped.map((item) => (
              <option key={item.type} value={item.type}>
                {typeName(item.type, item)}
              </option>
            ))}
          </Select>
        )}
        <Input type="search" className="w-44 max-sm:min-w-0 max-sm:flex-1" value={search} placeholder={t("map.search")} aria-label={t("map.search")} onChange={(event) => setSearch(event.target.value)} />
        {canReview && (
          <Button variant={picking ? "secondary" : "primary"} className="sm:order-last sm:ms-auto" aria-pressed={picking} icon={<Crosshair className="size-4" />} onClick={() => (picking ? (setPicking(false), setArea(null)) : (setPicking(true), close()))}>
            {t("map.area")}
          </Button>
        )}
        <div role="group" aria-label={t("map.status.label")} className="scroll-slim flex gap-1.5 overflow-x-auto max-sm:w-full">
          {LEGEND.map((tone) => (
            <button
              key={tone}
              type="button"
              aria-pressed={!hidden.has(tone)}
              onClick={() => setHidden((old) => new Set(old.has(tone) ? [...old].filter((item) => item !== tone) : [...old, tone]))}
              className={clsx("press inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-line bg-surface px-3 text-sm max-md:h-11", hidden.has(tone) ? "text-ink-muted line-through opacity-70" : "hover:border-line-strong")}
            >
              <span className={`map-${tone} size-2.5 rounded-full bg-(--pin)`} aria-hidden />
              {t(`map.status.${tone}`)} <span className="tnum text-xs text-ink-muted">{counts[tone]}</span>
            </button>
          ))}
          {counts.scanning > 0 && (
            <span className="inline-flex h-8 shrink-0 items-center gap-1.5 px-2 text-sm text-accent" role="status">
              <LoaderCircle className="size-3.5 animate-spin" aria-hidden /> {t("map.status.scanning")} {counts.scanning}
            </span>
          )}
        </div>
      </div>
      <div className="relative isolate min-h-0 flex-1 overflow-hidden rounded-lg border border-line">
        <MapCanvas pins={pins} fresh={fresh} selected={current?.ref} onSelect={(pin) => { setPicking(false); setArea(null); setSelected(pin); }} picking={picking} area={area} onArea={place} scanning={scanning} tiles={tiles} focus={focus} onReady={setView} />
        {view && !current && <MapControls map={view} className="bottom-3" />}
        {picking && <AreaPanel finders={finders} area={area} onRadius={(metres) => setArea((old) => old && { ...old, radius_m: metres })} onFit={fit} onClose={() => { setPicking(false); setArea(null); }} />}
        {!items.length && !checking.size && !picking && (
          <div className="pointer-events-none absolute inset-0 z-[1000] grid place-items-center p-(--card-p)">
            <div className="rounded-lg border border-line bg-elevated px-5 py-4 text-center shadow-pop">
              <p className="font-medium">{t(search ? "queue.noMatches" : "map.empty")}</p>
              {!search && <p className="text-sm text-ink-secondary">{t("map.emptyHelp")}</p>}
            </div>
          </div>
        )}
        {active.length > 0 && !picking && (
          <div className="absolute top-3 start-3 z-[1000] grid max-w-[calc(100%-1.5rem)] gap-2 max-sm:top-8">
            {active.map((run) => (
              <p key={run.id} role="status" className="flex items-center gap-2 truncate rounded-md border border-line bg-elevated px-3 py-1.5 text-sm shadow-pop">
                <LoaderCircle className="size-3.5 shrink-0 animate-spin text-accent" aria-hidden /> <span className="truncate">{run.message || t("map.running", { radius: distance(run.area!.radius_m) })}</span>
              </p>
            ))}
          </div>
        )}
        {data.total > items.length && <p className="absolute bottom-6 start-3 z-[900] rounded-md border border-line bg-elevated px-2.5 py-1 text-xs text-ink-secondary">{t("map.limited", { count: whole(items.length), total: whole(data.total) })}</p>}
        {current && <Drawer key={current.ref} pin={current} onClose={close} />}
      </div>
    </div>
  );
}
