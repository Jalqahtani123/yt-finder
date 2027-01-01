/** Where the line goes inside a small box. Every number is safe to put into an SVG attribute, whatever the data. */
export interface Spark {
  /** The line, or "" with fewer than two values. */
  line: string;
  /** The same line closed along the bottom, for a light fill. "" when nothing changes. */
  area: string;
  /** The last value, or the only one. */
  dot: { x: number; y: number } | null;
}

export function spark(values: readonly number[], width = 84, height = 24, pad = 3): Spark {
  const points = values.filter((value) => Number.isFinite(value));
  if (!points.length) return { line: "", area: "", dot: null };
  const low = Math.min(...points);
  const range = Math.max(...points) - low;
  const round = (value: number) => Math.round(value * 10) / 10;
  const y = (value: number) => round(range ? pad + (1 - (value - low) / range) * (height - 2 * pad) : height / 2);
  if (points.length === 1) return { line: "", area: "", dot: { x: width / 2, y: height / 2 } };
  const x = (index: number) => round(pad + (index / (points.length - 1)) * (width - 2 * pad));
  const line = points.map((value, index) => `${x(index)},${y(value)}`).join(" ");
  const last = points.length - 1;
  return { line, area: range ? `${x(0)},${height} ${line} ${x(last)},${height}` : "", dot: { x: x(last), y: y(points[last]) } };
}
