import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { compact } from "../lib/format";
import { t } from "../lib/i18n";
import type { CreatorNetwork } from "../lib/types";

interface Point {
  id: number;
  title: string;
  views: number;
  approved: boolean;
  x: number;
  y: number;
  r: number;
}

const WIDTH = 900;

/** Each cluster is a hub with its members on a ring; clusters flow left to right in rows. */
function layout(data: CreatorNetwork): { points: Point[]; height: number } {
  const points: Point[] = [];
  let x = 0;
  let y = 0;
  let rowHeight = 0;
  for (const { members } of data.clusters.slice(0, 12)) {
    const ring = members.length > 1 ? Math.max(66, (members.length - 1) * 13) : 0;
    const size = ring * 2 + 90;
    if (x + size > WIDTH && x > 0) {
      x = 0;
      y += rowHeight;
      rowHeight = 0;
    }
    members.slice(0, 40).forEach((member, index) => {
      const angle = (2 * Math.PI * (index - 1)) / Math.max(1, Math.min(members.length, 40) - 1) - Math.PI / 2;
      points.push({
        id: member.id,
        title: member.title,
        views: member.avg_views,
        approved: member.status === "approved",
        x: x + size / 2 + (index ? Math.cos(angle) * ring : 0),
        y: y + size / 2 + (index ? Math.sin(angle) * ring : 0),
        r: Math.min(20, 6 + Math.sqrt(member.avg_views) / 14),
      });
    });
    x += size;
    rowHeight = Math.max(rowHeight, size);
  }
  return { points, height: y + rowHeight };
}

export function NetworkMap({ data }: { data: CreatorNetwork }) {
  const navigate = useNavigate();
  const { points, height } = useMemo(() => layout(data), [data]);
  const [active, setActive] = useState<Point | null>(null);
  const byId = new Map(points.map((point) => [point.id, point]));
  const edges = data.edges.filter((edge) => byId.has(edge.source) && byId.has(edge.target));
  const near = new Set(active ? edges.filter((e) => e.source === active.id || e.target === active.id).flatMap((e) => [e.source, e.target]) : []);
  return (
    <figure>
      <div className="scroll-slim overflow-x-auto">
        <svg viewBox={`0 0 ${WIDTH} ${height}`} className="min-w-[640px]" role="group" aria-label={t("settings.network.title")}>
          {edges.map((edge) => {
            const [a, b] = [byId.get(edge.source)!, byId.get(edge.target)!];
            const lit = active && (edge.source === active.id || edge.target === active.id);
            return (
              <line key={`${edge.source}-${edge.target}-${edge.kind}`} x1={a.x} y1={a.y} x2={b.x} y2={b.y} className={lit ? "stroke-accent" : "stroke-ink-muted"} strokeWidth={lit ? 2 : 1.25} strokeDasharray={edge.kind === "featured" ? undefined : "4 3"} />
            );
          })}
          {points.map((point) => (
            <g
              key={point.id}
              role="link"
              tabIndex={0}
              aria-label={`${point.title}, ${t("settings.network.views", { count: compact(point.views) })}`}
              className="cursor-pointer transition-opacity outline-none focus-visible:[&>circle]:stroke-accent"
              opacity={active && active.id !== point.id && !near.has(point.id) ? 0.35 : 1}
              onMouseEnter={() => setActive(point)}
              onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(point)}
              onBlur={() => setActive(null)}
              onClick={() => void navigate(`/queue?creator=${point.id}`)}
              onKeyDown={(e) => e.key === "Enter" && void navigate(`/queue?creator=${point.id}`)}
            >
              <circle cx={point.x} cy={point.y} r={point.r} strokeWidth="2" className={point.approved ? "fill-accent stroke-surface" : "fill-surface stroke-accent"} />
              <text x={point.x} y={point.y + point.r + 13} textAnchor="middle" paintOrder="stroke" strokeWidth="4" className="fill-ink-secondary stroke-surface text-xs">
                {point.title}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <figcaption className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-ink-secondary">
        <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-full bg-accent" />{t("settings.network.approved")}</span>
        <span className="flex items-center gap-1.5"><i className="size-2.5 rounded-full border-2 border-accent" />{t("settings.network.pending")}</span>
        <span className="flex items-center gap-1.5"><i className="w-4 border-t border-ink-muted" />{t("settings.network.featured")}</span>
        <span className="flex items-center gap-1.5"><i className="w-4 border-t border-dashed border-ink-muted" />{t("settings.network.mention")}</span>
        <span className="ms-auto">{active ? `${active.title}: ${t("settings.network.views", { count: compact(active.views) })}` : t("settings.network.size")}</span>
      </figcaption>
    </figure>
  );
}
