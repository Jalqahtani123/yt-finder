import { Table2, ChartNoAxesColumn } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Area, AreaChart, Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { shortDay } from "../lib/format";
import { t } from "../lib/i18n";
import { Bar as ShareBar, IconButton, Panel } from "./ui";

const AXIS = { fontSize: 11, fill: "var(--ink-muted)" } as const;

function TooltipCard({
  active,
  payload,
  label,
  series,
  suffix = "",
  few,
}: {
  active?: boolean;
  payload?: readonly { value?: unknown; payload?: { few?: boolean } }[];
  label?: ReactNode;
  series: string;
  suffix?: string;
  /** What to add where the number rests on little. */
  few?: string;
}) {
  const value = payload?.[0]?.value;
  if (!active || value === undefined || value === null) return null;
  return (
    <div className="rounded-md border border-line bg-elevated px-2.5 py-1.5 text-xs shadow-pop">
      <div className="font-semibold">
        {String(value)}
        {suffix} <span className="font-normal text-ink-secondary">{series}</span>
      </div>
      <div className="text-ink-secondary">{shortDay(String(label))}</div>
      {few && payload?.[0]?.payload?.few && <div className="mt-1 max-w-44 text-ink-secondary">{few}</div>}
    </div>
  );
}

/** Every chart can be read as a table, so nothing depends on hover or colour. */
export function ChartPanel({
  title,
  hint,
  columns,
  rows,
  empty,
  children,
}: {
  title: string;
  hint?: string;
  columns: [string, string];
  rows: [string, string | number][];
  empty?: string;
  children: ReactNode;
}) {
  const [table, setTable] = useState(false);
  return (
    <Panel
      title={title}
      hint={hint}
      actions={
        !empty && (
          <IconButton className="-my-1.5" label={t(table ? "common.viewChart" : "common.viewTable")} onClick={() => setTable(!table)}>
            {table ? <ChartNoAxesColumn className="size-4" /> : <Table2 className="size-4" />}
          </IconButton>
        )
      }
    >
      {empty ? (
        <p className="flex h-52 items-center justify-center text-sm text-ink-secondary">{empty}</p>
      ) : table ? (
        <div className="scroll-slim h-52 overflow-y-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-surface text-start text-ink-secondary">
              <tr>
                <th className="py-1 font-medium">{columns[0]}</th>
                <th className="py-1 text-end font-medium">{columns[1]}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, value]) => (
                <tr key={name} className="border-t border-line">
                  <td className="py-1">{name}</td>
                  <td className="py-1 text-end tnum">{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        children
      )}
    </Panel>
  );
}

export function DailyBars({ data, series }: { data: { day: string; value: number }[]; series: string }) {
  return (
    <ResponsiveContainer width="100%" height={208}>
      <BarChart data={data} margin={{ top: 6, right: 0, left: -24, bottom: 0 }} barCategoryGap={2}>
        <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
        <XAxis dataKey="day" tickFormatter={shortDay} tick={AXIS} tickLine={false} axisLine={false} minTickGap={40} />
        <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ fill: "var(--bg-sunken)" }} content={<TooltipCard series={series} />} />
        <Bar dataKey="value" fill="var(--accent)" radius={[4, 4, 0, 0]} maxBarSize={24} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  );
}

export function PercentLine({ data, series, few }: { data: { day: string; value: number | null; few?: boolean }[]; series: string; few?: string }) {
  return (
    <ResponsiveContainer width="100%" height={208}>
      <AreaChart data={data} margin={{ top: 6, right: 4, left: -16, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--border-subtle)" />
        <XAxis dataKey="day" tickFormatter={shortDay} tick={AXIS} tickLine={false} axisLine={false} minTickGap={40} />
        <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickFormatter={(v: number) => `${v}%`} tick={AXIS} tickLine={false} axisLine={false} />
        <Tooltip cursor={{ stroke: "var(--border-strong)" }} content={<TooltipCard series={series} suffix="%" few={few} />} />
        <Area
          dataKey="value"
          type="monotone"
          connectNulls
          stroke="var(--accent)"
          strokeWidth={2}
          fill="var(--accent)"
          fillOpacity={0.1}
          dot={false}
          activeDot={{ r: 5, stroke: "var(--bg-surface)", strokeWidth: 2 }}
          isAnimationActive={false}
        />
      </AreaChart>
    </ResponsiveContainer>
  );
}

/** Ranked bars with the value written beside each one. */
export function RankedBars({ rows, empty }: { rows: { label: string; value: number; note?: string }[]; empty?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-ink-secondary">{empty}</p>;
  const max = Math.max(...rows.map((row) => row.value));
  return (
    <ul className="grid gap-2">
      {rows.map((row) => (
        <li key={row.label} className="grid grid-cols-[minmax(0,8.5rem)_1fr_auto] items-center gap-3 text-sm">
          <span className="truncate" title={row.label}>
            {row.label}
          </span>
          <ShareBar share={row.value / max} />
          <span className="min-w-8 tnum text-end text-xs text-ink-secondary">{row.note ?? row.value}</span>
        </li>
      ))}
    </ul>
  );
}

export function Meter({ label, used, limit, alert }: { label: string; used: number; limit: number; alert?: boolean }) {
  const share = Math.min(1, used / limit);
  const tone = alert || share >= 0.95 ? "danger" : share >= 0.8 ? "warning" : "accent";
  return (
    <div>
      <div className="flex justify-between gap-2 text-sm">
        <span className="text-ink-secondary">{label}</span>
        <span className="tnum text-xs leading-5">
          {used.toLocaleString()}/{limit.toLocaleString()}
        </span>
      </div>
      <div role="meter" aria-label={label} aria-valuenow={used} aria-valuemin={0} aria-valuemax={limit} className="mt-1.5">
        <ShareBar share={share} tone={tone} />
      </div>
    </div>
  );
}
