const compactFormat = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const wholeFormat = new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 });

export const compact = (value: number) => compactFormat.format(value < 1000 ? Math.round(value) : value);
export const whole = (value: number) => wholeFormat.format(value);
/** "312 KB", "2.4 MB" */
export function bytes(value: number): string {
  const [size, unit] = value >= 2 ** 30 ? [value / 2 ** 30, "GB"] : value >= 2 ** 20 ? [value / 2 ** 20, "MB"] : [value / 1024, "KB"];
  return `${size >= 100 || unit === "KB" ? Math.round(size) : size.toFixed(1)} ${unit}`;
}
export const percent = (ratio: number, digits = 0) => `${(ratio * 100).toFixed(digits)}%`;

export const money = (value: number, currency = "USD", digits = 0) =>
  new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: digits }).format(value);

const relative = new Intl.RelativeTimeFormat(undefined, { numeric: "auto", style: "short" });

export function ago(value: string | null | undefined): string {
  if (!value) return "";
  const seconds = (new Date(value).getTime() - Date.now()) / 1000;
  const steps: [number, Intl.RelativeTimeFormatUnit][] = [
    [60, "second"],
    [3600, "minute"],
    [86400, "hour"],
    [2592000, "day"],
    [31536000, "month"],
  ];
  let divisor = 1;
  for (const [limit, unit] of steps) {
    if (Math.abs(seconds) < limit) return relative.format(Math.round(seconds / divisor), unit);
    divisor = limit;
  }
  return relative.format(Math.round(seconds / 31536000), "year");
}

export const dateTime = (value: string, timeZone?: string) =>
  new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short", timeZone }).format(new Date(value));

export const shortDay = (value: string) =>
  new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", timeZone: "UTC" }).format(new Date(value));

const regionNames = new Intl.DisplayNames(undefined, { type: "region" });
const languageNames = new Intl.DisplayNames(undefined, { type: "language" });

export function region(code: string): string {
  try {
    return /^[A-Z]{2}$/.test(code) ? (regionNames.of(code) ?? code) : "";
  } catch {
    return code;
  }
}

export function languageName(code: string): string {
  try {
    return /^[a-z]{2,3}$/.test(code) ? (languageNames.of(code) ?? code) : "";
  } catch {
    return code;
  }
}

/** How much time is left: "7:12:08", and "2:05" in the last hour. */
export function left(ms: number): string {
  const seconds = Math.max(0, Math.ceil(ms / 1000));
  const [hours, minutes, rest] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, String(seconds % 60).padStart(2, "0")];
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

export const clock = (value: string) =>
  new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(new Date(value));
