import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useMemo, useRef } from "react";
import Supercluster, { type ClusterProperties } from "supercluster";
import { t } from "../lib/i18n";
import type { EntityKind, MapPin } from "../lib/types";
import { KIND_ICON } from "./EntityCard";

export interface Area {
  lat: number;
  lng: number;
  radius_m: number;
}
export type PinLook = "pending" | "shortlisted" | "approved" | "contacted" | "rejected" | "scanning";
/** What a group of pins is counted by: the three outcomes, and what is being checked. */
type Tone = "approved" | "pending" | "rejected" | "scanning";
type Tally = Record<Tone, number>;
type Properties = { pin: MapPin };

export const SHORTLIST_FROM = 85;
const TALKING = ["contacted", "replied", "booked"];
export function lookOf(pin: Pick<MapPin, "status" | "score" | "stage">): PinLook {
  if (pin.status === "scanning") return "scanning";
  if (pin.status === "approved") return TALKING.includes(pin.stage ?? "") ? "contacted" : "approved";
  if (["rejected", "banned", "skipped"].includes(pin.status)) return "rejected";
  return (pin.score ?? 0) >= SHORTLIST_FROM ? "shortlisted" : "pending";
}
const TONE: Record<PinLook, Tone> = { pending: "pending", shortlisted: "pending", approved: "approved", contacted: "approved", rejected: "rejected", scanning: "scanning" };
const TONES: Tone[] = ["approved", "pending", "rejected", "scanning"];

const MARK: Record<PinLook, string> = {
  pending: "",
  scanning: "",
  shortlisted: '<span class="map-mark"></span>',
  contacted: '<span class="map-mark"></span>',
  approved: '<span class="map-mark"><svg viewBox="0 0 24 24"><path d="M4 13l5 5L20 6"/></svg></span>',
  rejected: '<span class="map-mark"><svg viewBox="0 0 24 24"><path d="M5 5l14 14M19 5L5 19"/></svg></span>',
};

const pinIcon = (pin: MapPin, look: PinLook, selected: boolean, fresh: boolean) =>
  L.divIcon({
    className: `map-pin map-${look}${selected ? " map-selected" : ""}${fresh ? " map-drop" : ""}`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    html: `<span class="map-core"><svg aria-hidden="true"><use href="#kind-${pin.entity_type}"/></svg>${MARK[look]}</span>`,
  });

/** A ring showing how the group is made up, with its size in the middle. */
function clusterIcon(tally: Tally, count: number) {
  const size = count < 10 ? 36 : count < 100 ? 42 : 50;
  const turn = 2 * Math.PI * 15;
  let from = 0;
  const arcs = TONES.filter((tone) => tally[tone]).map((tone) => {
    const length = (tally[tone] / count) * turn;
    const arc = `<circle class="map-arc map-${tone}" cx="20" cy="20" r="15" stroke-dasharray="${length} ${turn - length}" stroke-dashoffset="${-from}"/>`;
    from += length;
    return arc;
  });
  return L.divIcon({
    className: "map-cluster",
    iconSize: [size, size],
    html: `<svg viewBox="0 0 40 40" aria-hidden="true"><circle class="map-plate" cx="20" cy="20" r="18"/><g transform="rotate(-90 20 20)">${arcs.join("")}</g></svg><span class="cluster-count">${count > 999 ? `${(count / 1000).toFixed(1)}k` : count}</span>`,
  });
}

interface Props {
  pins: MapPin[];
  fresh: ReadonlySet<string>;
  selected?: string;
  /** The pin whose row in the list has the pointer or the focus. */
  lit?: string | null;
  onSelect: (pin: MapPin) => void;
  onHover?: (ref: string | null) => void;
  picking: boolean;
  area: Area | null;
  onArea: (centre: { lat: number; lng: number }) => void;
  scanning: Area[];
  tiles: { url: string; attribution: string };
  focus?: { lat: number; lng: number };
  start?: { lat: number; lng: number; zoom: number } | null;
  onReady: (map: L.Map) => void;
}

export function MapCanvas(props: Props) {
  const { pins, fresh, selected, lit, picking, area, scanning, tiles, focus, onReady } = props;
  const node = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map>(null);
  const layer = useRef<L.LayerGroup>(null);
  const markers = useRef(new Map<string, { marker: L.Marker; look: string; holds?: number }>());
  const placed = useRef(false);
  const latest = useRef(props);
  useEffect(() => {
    latest.current = props;
  });

  const index = useMemo(() => {
    const cluster = new Supercluster<Properties, Tally>({
      radius: 56,
      maxZoom: 16,
      map: ({ pin }) => ({ approved: 0, pending: 0, rejected: 0, scanning: 0, [TONE[lookOf(pin)]]: 1 }),
      reduce: (sum, one) => {
        for (const tone of TONES) sum[tone] += one[tone];
      },
    });
    cluster.load(pins.map((pin) => ({ type: "Feature", geometry: { type: "Point", coordinates: [pin.lng, pin.lat] }, properties: { pin } })));
    return cluster;
  }, [pins]);

  useEffect(() => {
    const start = latest.current.start;
    const created = L.map(node.current!, { zoomControl: false, worldCopyJump: true, minZoom: 2, maxZoom: 19, attributionControl: false }).setView(start ? [start.lat, start.lng] : [25, 5], start?.zoom ?? 2);
    placed.current = !!start && !latest.current.focus;
    map.current = created;
    layer.current = L.layerGroup().addTo(created);
    created.on("click", (event) => latest.current.picking && latest.current.onArea(event.latlng.wrap()));
    onReady(created);
    const resize = new ResizeObserver(() => created.invalidateSize());
    resize.observe(node.current!);
    const known = markers.current;
    return () => {
      resize.disconnect();
      known.clear();
      placed.current = false;
      created.remove();
    };
  }, [onReady]);

  useEffect(() => {
    const osm = `&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">${t("map.contributors")}</a>`;
    const report = `<a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noreferrer">${t("map.reportIssue")}</a>`;
    const extra = tiles.attribution.replace(/[<>&]/g, "");
    // OpenStreetMap's tile policy asks for a visible credit and a Referer, which the page's own policy would drop.
    const base = L.tileLayer(tiles.url, { maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin" }).addTo(map.current!);
    // Panels open from the bottom on a phone, and nothing may cover the credit.
    const credit = L.control.attribution({ prefix: false, position: window.innerWidth < 1024 ? "topright" : "bottomleft" }).addTo(map.current!);
    [osm, extra, report].filter(Boolean).forEach((text) => credit.addAttribution(text));
    return () => {
      base.remove();
      credit.remove();
    };
  }, [tiles.url, tiles.attribution]);

  // Start where the results are. Later results never move the map under the person's hand.
  useEffect(() => {
    if (placed.current || !map.current) return;
    if (focus) map.current.setView([focus.lat, focus.lng], 15);
    else if (pins.length) map.current.fitBounds(L.latLngBounds(pins.map((pin) => [pin.lat, pin.lng])).pad(0.12), { maxZoom: 14 });
    else return;
    placed.current = true;
  }, [pins, focus]);

  useEffect(() => {
    const view = map.current;
    const group = layer.current;
    if (!view || !group) return;
    const draw = () => {
      const bounds = view.getBounds().pad(0.2);
      const wanted = new Set<string>();
      const put = (key: string, look: string, at: L.LatLngTuple, icon: () => L.DivIcon, label: string, onClick: () => void, raised: boolean, holds?: number) => {
        wanted.add(key);
        const old = markers.current.get(key);
        if (old?.look === look) return;
        old?.marker.remove();
        const marker = L.marker(at, { icon: icon(), keyboard: true, title: label, riseOnHover: true, zIndexOffset: raised ? 1000 : 0 }).on("click", onClick).addTo(group);
        const element = marker.getElement();
        element?.setAttribute("aria-label", label);
        element?.addEventListener("keydown", (event) => {
          if (event.key !== "Enter" && event.key !== " ") return;
          event.preventDefault();
          onClick();
        });
        if (holds === undefined) {
          const hover = (ref: string | null) => () => latest.current.onHover?.(ref);
          element?.addEventListener("mouseenter", hover(key));
          element?.addEventListener("mouseleave", hover(null));
          element?.addEventListener("focus", hover(key));
          element?.addEventListener("blur", hover(null));
        }
        markers.current.set(key, { marker, look, holds });
      };
      const box: [number, number, number, number] = [Math.max(-180, bounds.getWest()), Math.max(-85, bounds.getSouth()), Math.min(180, bounds.getEast()), Math.min(85, bounds.getNorth())];
      for (const feature of index.getClusters(box, Math.round(view.getZoom()))) {
        const [lng, lat] = feature.geometry.coordinates as [number, number];
        if ("cluster" in feature.properties && feature.properties.cluster) {
          const { cluster_id, point_count: count, ...tally } = feature.properties as ClusterProperties & Tally;
          const look = `${cluster_id}:${TONES.map((tone) => tally[tone]).join(".")}`;
          const open = () => view.setView([lat, lng], Math.min(17, index.getClusterExpansionZoom(cluster_id)));
          put(`c${lat.toFixed(5)},${lng.toFixed(5)}`, look, [lat, lng], () => clusterIcon(tally, count), t("map.cluster", { count }), open, false, cluster_id);
        } else {
          const { pin } = feature.properties as Properties;
          const look = lookOf(pin);
          const isSelected = pin.ref === selected;
          put(pin.ref, `${look}${isSelected}`, [lat, lng], () => pinIcon(pin, look, isSelected, fresh.has(pin.ref)), `${pin.title}, ${t(`map.status.${look}`)}`, () => latest.current.onSelect(pin), isSelected);
        }
      }
      for (const [key, { marker }] of markers.current)
        if (!wanted.has(key)) {
          marker.remove();
          markers.current.delete(key);
        }
    };
    draw();
    view.on("moveend", draw);
    return () => {
      view.off("moveend", draw);
    };
  }, [index, selected, fresh]);

  // Light up the pin of the row under the pointer, or the group it is in. Only its own element changes.
  useEffect(() => {
    if (!lit) return;
    const known = markers.current;
    const inside = (id: number) => index.getLeaves(id, Infinity).some((leaf) => leaf.properties.pin.ref === lit);
    const found = known.get(lit) ?? [...known.values()].find((item) => item.holds !== undefined && inside(item.holds));
    const element = found?.marker.getElement();
    element?.classList.add("map-lit");
    return () => element?.classList.remove("map-lit");
  }, [lit, index]);

  // Bring a chosen pin into sight: close enough that it is not inside a group, and clear of the card beside it.
  const sought = useRef(index);
  useEffect(() => {
    sought.current = index;
  });
  useEffect(() => {
    const view = map.current;
    const pin = latest.current.pins.find((item) => item.ref === selected);
    if (!view || !pin || !placed.current) return;
    const alone = (zoom: number) => sought.current.getClusters([pin.lng - 1e-5, pin.lat - 1e-5, pin.lng + 1e-5, pin.lat + 1e-5], zoom).some((feature) => "pin" in feature.properties && feature.properties.pin.ref === pin.ref);
    const now = Math.round(view.getZoom());
    let zoom = now;
    while (zoom < 17 && !alone(zoom)) zoom += 1;
    if (zoom !== now) view.setView([pin.lat, pin.lng], zoom);
    else view.panInside([pin.lat, pin.lng], { paddingTopLeft: [60, 60], paddingBottomRight: [60, window.innerWidth < 768 ? view.getSize().y * 0.6 : 60] });
  }, [selected]);

  useEffect(() => {
    if (!area || !map.current) return;
    const at: L.LatLngTuple = [area.lat, area.lng];
    const circle = L.circle(at, { radius: area.radius_m, className: "map-area", interactive: false }).addTo(map.current);
    const handle = L.marker(at, { draggable: true, title: t("map.areaMoved"), icon: L.divIcon({ className: "map-handle", iconSize: [18, 18] }), zIndexOffset: 2000 })
      .on("drag", (event) => circle.setLatLng((event as L.LeafletMouseEvent).latlng))
      .on("dragend", () => latest.current.onArea(handle.getLatLng().wrap()))
      .addTo(map.current);
    return () => {
      circle.remove();
      handle.remove();
    };
  }, [area]);

  useEffect(() => {
    const circles = scanning.map((one) => L.circle([one.lat, one.lng], { radius: one.radius_m, className: "map-area map-scanning-area", interactive: false }).addTo(map.current!));
    return () => circles.forEach((circle) => circle.remove());
  }, [scanning]);

  return (
    <>
      <svg className="hidden" aria-hidden>
        {(Object.keys(KIND_ICON) as EntityKind[]).map((kind) => {
          const Icon = KIND_ICON[kind];
          return (
            <symbol key={kind} id={`kind-${kind}`} viewBox="0 0 24 24">
              <Icon />
            </symbol>
          );
        })}
      </svg>
      <div ref={node} role="region" aria-label={t("map.label")} data-picking={picking} className="size-full" />
    </>
  );
}
