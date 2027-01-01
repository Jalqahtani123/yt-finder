import clsx from "clsx";
import { spark } from "../lib/sparkline";

const COLOR = { accent: "var(--accent)", positive: "var(--positive)", warning: "var(--warning)" };

/** The shape of a trend in a tiny space. It always stands beside its number, so screen readers skip it. */
export function Sparkline({ values, tone = "accent", area, className }: { values: readonly number[]; tone?: keyof typeof COLOR; area?: boolean; className?: string }) {
  const { line, area: under, dot } = spark(values);
  const color = COLOR[tone];
  return (
    <svg viewBox="0 0 84 24" width={84} height={24} aria-hidden="true" className={clsx("block shrink-0", className)}>
      {!dot && <line x1={3} x2={81} y1={12} y2={12} stroke="var(--border-strong)" strokeWidth={1.5} strokeDasharray="3 4" />}
      {area && under && <polygon points={under} fill={color} opacity={0.12} />}
      {line && <polyline points={line} fill="none" stroke={color} strokeWidth={1.5} strokeLinecap="round" strokeLinejoin="round" />}
      {dot && <circle cx={dot.x} cy={dot.y} r={2.5} fill={color} />}
    </svg>
  );
}
