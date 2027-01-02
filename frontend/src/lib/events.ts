import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

/** Which cached data each server event makes stale. */
const STALE: Record<string, string[]> = {
  activity: ["dashboard"],
  "creator.found": ["dashboard", "creators", "badges", "duplicates"],
  "creator.updated": ["dashboard", "creators", "outreach", "promos", "badges", "notes", "duplicates"],
  "entity.scanning": [],
  "entity.found": ["dashboard", "entities", "badges", "duplicates"],
  "entity.updated": ["dashboard", "entities", "learning", "outreach", "badges", "notes", "duplicates"],
  feedback: ["dashboard", "creators", "learning", "outreach", "badges"],
  quota: ["dashboard"],
  engine: ["dashboard"],
  cycle: ["dashboard", "learning"],
  rules: ["learning"],
  plugins: ["plugins", "entities", "discover", "mcp"],
  "plugin.run": ["plugin-runs"],
  integrations: ["integrations", "plugins", "discover", "mcp"],
  outreach: ["outreach", "badges"],
  promos: ["promos"],
  browser: ["browser", "badges"],
};

type Listener = (data: never) => void;
const listeners = new Map<string, Set<Listener>>();

/** React to an event's own data, for what should appear before a refetch. */
export function onServerEvent<T>(type: string, listener: (data: T) => void): () => void {
  const group = listeners.get(type) ?? new Set<Listener>();
  listeners.set(type, group.add(listener as Listener));
  return () => group.delete(listener as Listener);
}

/** One event stream per tab. Bursts are coalesced so a busy cycle refetches about twice a second. */
export function useLiveEvents(workspaceId: number | undefined): boolean {
  const client = useQueryClient();
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    if (!workspaceId) return;
    const source = new EventSource("/api/events");
    const pending = new Set<string>();
    let timer: number | undefined;
    const flush = () => {
      timer = undefined;
      for (const key of pending) void client.invalidateQueries({ queryKey: [key] });
      pending.clear();
    };
    source.addEventListener("ready", () => setConnected(true));
    source.onerror = () => setConnected(false);
    for (const [event, keys] of Object.entries(STALE)) {
      source.addEventListener(event, (message: MessageEvent<string>) => {
        const group = listeners.get(event);
        if (group?.size) {
          const data = JSON.parse(message.data) as never;
          group.forEach((listener) => listener(data));
        }
        if (!keys.length) return;
        keys.forEach((key) => pending.add(key));
        timer ??= window.setTimeout(flush, 400);
      });
    }
    return () => {
      source.close();
      window.clearTimeout(timer);
      setConnected(false);
    };
  }, [client, workspaceId]);

  return connected;
}
