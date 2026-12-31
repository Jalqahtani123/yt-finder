import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

/** Which cached data each server event makes stale. */
const STALE: Record<string, string[]> = {
  activity: ["dashboard"],
  "creator.found": ["dashboard", "creators"],
  "creator.updated": ["dashboard", "creators", "outreach", "promos"],
  "entity.found": ["dashboard", "entities"],
  "entity.updated": ["dashboard", "entities", "learning", "outreach"],
  feedback: ["dashboard", "creators", "learning", "outreach"],
  quota: ["dashboard"],
  engine: ["dashboard"],
  cycle: ["dashboard", "learning"],
  rules: ["learning"],
  plugins: ["plugins", "entities"],
  "plugin.run": ["plugin-runs"],
  integrations: ["integrations", "plugins"],
  outreach: ["outreach"],
  promos: ["promos"],
  browser: ["browser"],
};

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
      source.addEventListener(event, () => {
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
