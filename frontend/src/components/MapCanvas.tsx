import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect, useMemo, useRef } from "react";
import Supercluster, { type ClusterProperties } from "supercluster";
import { t } from "../lib/i18n";
import type { MapPin } from "../lib/types";

export interface Area {
  lat: number;
  lng: number;
  radius_m: number;
}
export type PinTone = "approved" | "pending" | "rejected" | "scanning";
type Tally = Record<PinTone, number>;
type Properties = { pin: MapPin };

export const toneOf = (status: string): PinTone => (status === "approved" || status === "scanning" ? status : status === "rejected" || status === "banned" ? "rejected" : "pending");
const TONES: PinTone[] = ["approved", "pending", "rejected", "scanning"];
/** A shape as well as a colour, so status never depends on colour alone. */
const GLYPH: Record<PinTone, string> = {
  approved: '<path d="M8.6 12.2l2.2 2.2 4.6-4.8"/>',
  pending: '<circle cx="12" cy="12" r="2.6" fill="currentColor" stroke="none"/>',
  rejected: '<path d="M9.4 9.4l5.2 5.2M14.6 9.4l-5.2 5.2"/>',
  scanning: '<path d="M12 8v4l2.6 1.6"/>',
};

const pinIcon = (tone: PinTone, selected: boolean, fresh: boolean) =>
  L.divIcon({
    className: `map-pin map-${tone}${selected ? " map-selected" : ""}${fresh ? " map-drop" : ""}`,
    iconSize: [30, 38],
    iconAnchor: [15, 36],
    html: `<svg viewBox="0 0 24 31" aria-hidden="true"><path class="map-body" d="M12 .8C5.8.8.9 5.7.9 11.9c0 7.6 8.5 16.2 10.3 17.9.4.4 1.1.4 1.5 0 1.9-1.7 10.4-10.3 10.4-17.9C23.1 5.7 18.2.8 12 .8Z"/><g class="map-glyph">${GLYPH[tone]}</g></svg>`,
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
    html: `<svg viewBox="0 0 40 40" aria-hidden="true"><circle class="map-plate" cx="20" cy="20" r="18"/><g transform="rotate(-90 20 20)">${arcs.join("")}</g></svg><span>${count > 999 ? `${(count / 1000).toFixed(1)}k` : count}</span>`,
  });
}

interface Props {
  pins: MapPin[];
  fresh: ReadonlySet<string>;
  selected?: string;
  onSelect: (pin: MapPin) => void;
  picking: boolean;
  area: Area | null;
  onArea: (centre: { lat: number; lng: number }) => void;
  scanning: Area[];
  tiles: { url: string; attribution: string };
  focus?: { lat: number; lng: number };
  onReady: (map: L.Map) => void;
}

export function MapCanvas(props: Props) {
  const { pins, fresh, selected, picking, area, scanning, tiles, focus, onReady } = props;
  const node = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map>(null);
  const layer = useRef<L.LayerGroup>(null);
  const markers = useRef(new Map<string, { marker: L.Marker; look: string }>());
  const placed = useRef(false);
  const latest = useRef(props);
  useEffect(() => {
    latest.current = props;
  });

  const index = useMemo(() => {
    const cluster = new Supercluster<Properties, Tally>({
      radius: 56,
      maxZoom: 16,
      map: ({ pin }) => ({ approved: 0, pending: 0, rejected: 0, scanning: 0, [toneOf(pin.status)]: 1 }),
      reduce: (sum, one) => {
        for (const tone of TONES) sum[tone] += one[tone];
      },
    });
    cluster.load(pins.map((pin) => ({ type: "Feature", geometry: { type: "Point", coordinates: [pin.lng, pin.lat] }, properties: { pin } })));
    return cluster;
  }, [pins]);

  useEffect(() => {
    const created = L.map(node.current!, { zoomControl: false, worldCopyJump: true, minZoom: 2, maxZoom: 19, attributionControl: false }).setView([25, 5], 2);
    L.control.zoom({ position: "bottomright" }).addTo(created);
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
    const credit = L.control.attribution({ prefix: false, position: window.innerWidth < 640 ? "topright" : "bottomleft" }).addTo(map.current!);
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
      const put = (key: string, look: string, at: L.LatLngTuple, icon: () => L.DivIcon, label: string, onClick: () => void, raised: boolean) => {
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
        markers.current.set(key, { marker, look });
      };
      const box: [number, number, number, number] = [Math.max(-180, bounds.getWest()), Math.max(-85, bounds.getSouth()), Math.min(180, bounds.getEast()), Math.min(85, bounds.getNorth())];
      for (const feature of index.getClusters(box, Math.round(view.getZoom()))) {
        const [lng, lat] = feature.geometry.coordinates as [number, number];
        if ("cluster" in feature.properties && feature.properties.cluster) {
          const { cluster_id, point_count: count, ...tally } = feature.properties as ClusterProperties & Tally;
          const look = TONES.map((tone) => tally[tone]).join(".");
          const open = () => view.setView([lat, lng], Math.min(17, index.getClusterExpansionZoom(cluster_id)));
          put(`c${lat.toFixed(5)},${lng.toFixed(5)}`, look, [lat, lng], () => clusterIcon(tally, count), t("map.cluster", { count }), open, false);
        } else {
          const { pin } = feature.properties as Properties;
          const tone = toneOf(pin.status);
          const isSelected = pin.ref === selected;
          put(pin.ref, `${tone}${isSelected}`, [lat, lng], () => pinIcon(tone, isSelected, fresh.has(pin.ref)), `${pin.title}, ${t(`map.status.${tone}`)}`, () => latest.current.onSelect(pin), isSelected);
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

  return <div ref={node} role="region" aria-label={t("map.label")} data-picking={picking} className="size-full" />;
}
