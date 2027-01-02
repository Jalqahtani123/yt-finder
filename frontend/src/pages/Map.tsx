import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import type { LatLngBounds, Map as LeafletMap } from "leaflet";
import { Crosshair, List, LoaderCircle, PanelLeftOpen } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { BusyRun, isBusy } from "../components/BusyRun";
import { canDecide } from "../components/LeadActions";
import { openSkipMenu } from "../components/SkipMenu";
import { SplitPaneResizer, usePane } from "../components/SplitPaneResizer";
import { Empty, LoadError } from "../components/Empty";
import { FilterChipsBar } from "../components/FilterChipsBar";
import { useLeadDrawer } from "../components/LeadDrawer";
import { lookOf, MapCanvas, type Area, type PinLook } from "../components/MapCanvas";
import { MapControls } from "../components/MapControls";
import { RejectModal } from "../components/review";
import { Button, IconButton, Input, PageSkeleton, Select } from "../components/ui";
import { Needs } from "../components/Needs";
import { useKeys } from "../hooks/useKeys";
import { useMedia } from "../hooks/useMedia";
import { useFilters } from "../hooks/useSavedView";
import { api } from "../lib/api";
import { useSetCurrent } from "../lib/current";
import { REASON_CHOICES, typeName, useEntityTypes } from "../lib/entities";
import { onServerEvent } from "../lib/events";
import { useTags } from "../lib/facets";
import { toQuery } from "../lib/filters";
import { whole } from "../lib/format";
import { t } from "../lib/i18n";
import { canRun, isActive, usePlugins, useRuns } from "../lib/plugins";
import { useReview, type Action } from "../lib/review";
import { useCan, useWorkspace } from "../lib/session";
import type { Entity, EntityKind, MapPin, PluginRun } from "../lib/types";
import { remember, viewOf } from "../lib/viewState";
import { AreaPanel, distance, MIN_RADIUS } from "./map/AreaPanel";
import { PinList } from "./map/PinList";
import { PinPreview } from "./map/PinPreview";

const LEGEND: PinLook[] = ["pending", "shortlisted", "approved", "contacted", "rejected"];
const NO_PINS: MapPin[] = [];
const NO_AREAS: Area[] = [];

interface PinData {
  items: MapPin[];
  total: number;
}

/** Pins as the server reports them: blue while a find is being scored, then its real colour. */
function useLivePins(queryKey: unknown[], onSettled: (was: string, now: string) => void) {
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
        onSettled(was, pin.ref);
        client.setQueryData<PinData>(JSON.parse(key) as unknown[], (old) => old && { items: [...old.items.filter((item) => item.ref !== pin.ref), { subtitle: "", ...pin }], total: old.total + 1 });
      }),
      onServerEvent<PluginRun>("plugin.run", (run) => !isActive(run) && setChecking(new Map())),
    ];
    return () => stops.forEach((stop) => stop());
  }, [client, key, onSettled]);
  return { checking, fresh };
}

const near = (value: number) => Number(value.toFixed(6));

export default function WorldMap() {
  const canReview = useCan("REVIEWER");
  const wide = useMedia("(min-width: 64rem)");
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = useFilters();
  const tags = useTags();
  const workspace = useWorkspace()?.id;
  const [left] = useState(() => viewOf(workspace ?? 0).map); // how it was left. It only matters at the start
  const [type, setType] = useState<EntityKind | "">("");
  const [search, setSearch] = useState("");
  const [hidden, setHidden] = useState<ReadonlySet<PinLook>>(() => new Set(LEGEND.filter((look) => left.hidden.includes(look))));
  const [area, setArea] = useState<Area | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [lit, setLit] = useState<string | null>(null);
  const [hovered, setHovered] = useState<string | null>(null);
  const [listed, setListedState] = useState(left.list); // until someone decides, open where there is room
  const [view, setView] = useState<LeafletMap | null>(null);
  const [bounds, setBounds] = useState<LatLngBounds | null>(null);
  const [rejecting, setRejecting] = useState(false);
  const [drawer, openDrawer] = useLeadDrawer();
  const pane = usePane("map");
  const plugins = usePlugins().data;
  const types = useEntityTypes().data ?? [];
  const runs = useRuns().data;
  const queryKey = ["entities", "map", type, search, toQuery(filters)];
  const { data, error, refetch } = useQuery({ queryKey, queryFn: () => api.get<PinData>(`/entities/map?type=${type}&search=${encodeURIComponent(search)}${toQuery(filters)}`), placeholderData: (previous) => previous });
  const follow = useCallback((was: string, now: string) => setSelected((old) => (old === was ? now : old)), []);
  const { checking, fresh } = useLivePins(queryKey, follow);
  const focusId = Number(params.get("focus")) || 0;
  const items = data?.items ?? NO_PINS;
  const focus = items.find((pin) => pin.id === focusId);

  const pins = useMemo(() => [...items, ...checking.values()].filter((pin) => !hidden.has(lookOf(pin))), [items, checking, hidden]);
  const inView = useMemo(() => pins.filter((pin) => bounds?.contains([pin.lat, pin.lng])).sort((a, b) => (b.score ?? 0) - (a.score ?? 0)), [pins, bounds]);
  const counts = useMemo(() => {
    const result: Record<PinLook, number> = { pending: 0, shortlisted: 0, approved: 0, contacted: 0, rejected: 0, scanning: checking.size };
    for (const pin of items) result[lookOf(pin)] += 1;
    return result;
  }, [items, checking]);
  const active = useMemo(() => (runs ?? []).filter((run) => isActive(run) && run.area), [runs]);
  const scanning = useMemo(() => (active.length ? active.map((run) => run.area!) : NO_AREAS), [active]);
  // After a decision the list holds the pin's new status, so the card follows it. A skipped pin leaves the map.
  const current = (selected ? (items.find((pin) => pin.ref === selected) ?? checking.get(selected)) : params.has("focus") ? focus : undefined) ?? null;
  const finders = (plugins?.items ?? []).filter((plugin) => canRun(plugin) && plugin.capabilities.includes("geo_plot"));
  const mapped = types.filter((item) => item.type !== "creator" && Object.keys(item.counts).length > 0);

  const entityId = current && current.status !== "scanning" ? current.id : undefined;
  const one = useQuery({ queryKey: ["entities", "one", String(entityId)], queryFn: () => api.get<Entity>(`/entities/${entityId}`), enabled: !!entityId });
  const entity = one.data;
  const { decide, undo } = useReview<Entity>("entities");
  useSetCurrent(entity?.ref, entity?.title, entity?.entity_type);

  const close = useCallback(() => {
    setSelected(null);
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        next.delete("focus");
        return next;
      },
      { replace: true },
    );
  }, [setParams]);
  const act = (action: Action) => {
    if (!entity || !canReview || decide.isPending) return;
    if (action === "reject") setRejecting(true);
    else decide.mutate({ item: entity, action });
  };
  useKeys((event) => {
    if (!current) return false;
    const key = event.key.toLowerCase();
    if (key === "escape") close();
    else if (key === "d" && entity) openDrawer(entity.ref);
    else if (entity && canReview && canDecide(entity) && ["a", "r"].includes(key)) act(key === "a" ? "approve" : "reject");
    else if (entity && canReview && key === "s") openSkipMenu();
    else return false;
    return true;
  });

  const ready = useCallback((map: LeafletMap) => {
    setView(map);
    const update = () => setBounds(map.getBounds());
    map.on("moveend resize", update);
    map.on("moveend", () => {
      const at = map.getCenter().wrap();
      remember(workspace, "map", { at: { lat: near(at.lat), lng: near(at.lng), zoom: map.getZoom() } });
    });
    update();
  }, [workspace]);
  const setListed = (open: boolean) => {
    setListedState(open);
    if (wide) remember(workspace, "map", { list: open });
  };
  const toggleLook = (look: PinLook) => {
    const next = new Set(hidden);
    if (!next.delete(look)) next.add(look);
    setHidden(next);
    remember(workspace, "map", { hidden: [...next] });
  };
  const place = useCallback((centre: { lat: number; lng: number }) => setArea((old) => ({ lat: near(centre.lat), lng: near(centre.lng), radius_m: old?.radius_m ?? left.radius })), [left.radius]);
  const searchView = () => {
    if (!view) return;
    close();
    const seen = view.getBounds();
    const centre = seen.getCenter().wrap();
    const reach = Math.min(centre.distanceTo([seen.getNorth(), centre.lng]), centre.distanceTo([centre.lat, seen.getEast()]));
    setArea({ lat: near(centre.lat), lng: near(centre.lng), radius_m: Math.round(Math.min(25_000, Math.max(MIN_RADIUS, reach * 0.9)) / 50) * 50 });
  };
  const pick = (pin: MapPin) => {
    setArea(null);
    setSelected(pin.ref);
    if (!wide) setListed(false);
  };
  const tiles = useMemo(() => ({ url: plugins?.map.tile_url ?? "", attribution: plugins?.map.attribution ?? "" }), [plugins?.map.tile_url, plugins?.map.attribution]);

  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data || !plugins) return <PageSkeleton />;
  const latest = runs?.find((run) => run.area);
  const busy = !current && isBusy(latest);
  const open = listed ?? wide;
  const list = open && (wide || (!area && !current)) && (
    <PinList
      pins={inView}
      current={current?.ref}
      hovered={hovered}
      onLight={setLit}
      onPick={pick}
      onClose={() => setListed(false)}
      sheet={!wide}
      filters={<FilterChipsBar compact value={filters} onChange={setFilters} tags={tags} total={inView.length} />}
    />
  );
  return (
    <div className="flex h-[calc(100dvh-3.25rem-1.25rem-6rem)] min-h-96 flex-col gap-3 md:-mb-5 md:h-[calc(100dvh-3.25rem-1.25rem-1.25rem)]">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="me-2 text-2xl font-semibold tracking-tight max-sm:sr-only">{t("map.title")}</h1>
        {wide && !open && (
          <IconButton label={t("map.showList")} onClick={() => setListed(true)}>
            <PanelLeftOpen className="size-4 rtl:-scale-x-100" />
          </IconButton>
        )}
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
        <Needs role="REVIEWER">
          <Button variant={area ? "secondary" : "primary"} className="lg:order-last lg:ms-auto" aria-pressed={!!area} title={t("map.searchView")} icon={<Crosshair className="size-4" />} onClick={() => (area ? setArea(null) : searchView())}>
            {t("map.searchHere")}
          </Button>
        </Needs>
        <div role="group" aria-label={t("map.status.label")} className="scroll-slim flex gap-1 overflow-x-auto max-sm:w-full max-sm:gap-1.5">
          {LEGEND.map((tone) => (
            <button
              key={tone}
              type="button"
              aria-pressed={!hidden.has(tone)}
              onClick={() => toggleLook(tone)}
              className={clsx("press inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 text-sm max-md:h-11 max-md:px-3.5", hidden.has(tone) ? "text-ink-muted line-through opacity-70" : "hover:border-line-strong")}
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
      <div style={pane.style} className={clsx("flex min-h-0 flex-1", !(wide && list) && "gap-3")}>
        {wide && list}
        {wide && list && <SplitPaneResizer pane="start" label={t("map.resize")} width={pane.width} onResize={pane.resize} onReset={pane.reset} />}
        <div className="relative isolate min-h-0 min-w-0 flex-1 overflow-hidden rounded-lg border border-line">
          <MapCanvas pins={pins} fresh={fresh} selected={current?.ref} lit={lit} onHover={setHovered} onSelect={pick} picking={!!area} area={area} onArea={place} scanning={scanning} tiles={tiles} focus={focus} start={focusId ? null : left.at} onReady={ready} />
          {view && <MapControls map={view} className={current && !wide ? "max-md:top-8 max-md:bottom-auto bottom-3" : "bottom-3"} />}
          {!wide && !open && !current && !area && (
            <Button className="absolute start-3 bottom-3 z-[1000] shadow-overlay" icon={<List className="size-4" />} onClick={() => setListed(true)}>
              {t("map.list")} <span className="text-ink-secondary tnum">{whole(inView.length)}</span>
            </Button>
          )}
          {area && <AreaPanel finders={finders} area={area} onRadius={(metres) => {
                setArea((old) => old && { ...old, radius_m: metres });
                remember(workspace, "map", { radius: metres });
              }} onFit={searchView} onClose={() => setArea(null)} />}
          {!items.length && !checking.size && !area && (
            <div className="absolute inset-0 z-[900] grid place-items-center p-(--card-p)">
              <div className="rounded-lg bg-elevated shadow-overlay">
                <Empty mark={search ? "filter-slit" : "viewport-frame"} title={t(search ? "queue.noMatches" : "map.empty")} action={!search && <Needs role="REVIEWER"><Button variant="primary" onClick={searchView}>{t("map.searchHere")}</Button></Needs>}>
                  {search ? t("queue.noMatchesHelp") : t("map.emptyHelp")}
                </Empty>
              </div>
            </div>
          )}
          {(active.length > 0 || busy) && !area && (
            <div className="absolute start-3 top-3 z-[1000] grid max-w-[calc(100%-1.5rem)] gap-2 max-lg:top-8">
              {busy && latest && <BusyRun run={latest} name={plugins.items.find((item) => item.id === latest.plugin_id)?.name} />}
              {active.map((run) => (
                <p key={run.id} role="status" className="flex items-center gap-2 truncate rounded-md bg-elevated px-3 py-1.5 text-sm shadow-overlay">
                  <LoaderCircle className="size-3.5 shrink-0 animate-spin text-accent" aria-hidden /> <span className="truncate">{run.message || t("map.running", { radius: distance(run.area!.radius_m) })}</span>
                </p>
              ))}
            </div>
          )}
          {data.total > items.length && <p className="absolute end-16 bottom-3 z-[900] rounded-md border border-line bg-elevated px-2.5 py-1 text-xs text-ink-secondary">{t("map.limited", { count: whole(items.length), total: whole(data.total) })}</p>}
          {current && <PinPreview key={current.ref} pin={current} entity={entity} error={one.error} retry={() => void one.refetch()} act={act} undo={() => entity && undo.mutate(entity)} busy={decide.isPending || undo.isPending} onDetails={() => openDrawer(current.ref)} onClose={close} />}
          {!wide && list}
        </div>
      </div>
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
      {drawer}
    </div>
  );
}
