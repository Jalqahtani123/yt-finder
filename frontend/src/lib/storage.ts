/* Browser storage that never throws: it can be full, blocked by privacy settings, or hold something unreadable. */

type Area = "local" | "session";
const area = (name: Area) => (name === "local" ? window.localStorage : window.sessionStorage);

export function read(key: string, from: Area = "local"): string | null {
  try {
    return area(from).getItem(key);
  } catch {
    return null;
  }
}

export function write(key: string, value: string | null, to: Area = "local"): void {
  try {
    if (value === null) area(to).removeItem(key);
    else area(to).setItem(key, value);
  } catch {
    /* the choice lasts until the page is closed */
  }
}

export function readJson(key: string, from: Area = "local"): unknown {
  try {
    return JSON.parse(read(key, from) ?? "null");
  } catch {
    return null;
  }
}

export const writeJson = (key: string, value: unknown, to: Area = "local") => write(key, JSON.stringify(value), to);

/** Remove every key that starts with one of these. */
export function forget(...prefixes: string[]): void {
  try {
    for (const store of [window.localStorage, window.sessionStorage])
      for (const key of Object.keys(store)) if (prefixes.some((prefix) => key.startsWith(prefix))) store.removeItem(key);
  } catch {
    /* nothing was stored either */
  }
}
