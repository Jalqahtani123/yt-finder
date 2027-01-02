import { useQueryClient } from "@tanstack/react-query";
import { reachable } from "./api";
import { useCallback, useEffect, useRef, useState } from "react";

/** Which cached data each server event makes stale. */
const STALE: Record<string, string[]> = {
  activity: ["dashboard"],
  "creator.found": ["dashboard", "creators", "badges", "duplicates"],
  "creator.updated": ["dashboard", "creators", "outreach", "promos", "badges", "notes", "duplicates"],
  "entity.scanning": [],
  "entity.found": ["dashboard", "entities", "badges", "duplicates"],
  "entity.updated": ["dashboard", "entities", "learning", "outreach", "badges", "notes", "duplicates"],
  feedback: ["dashboard", "creators", "learning", "outreach", "badges"],
  quota: ["dashboard", "quota"],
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

const PATIENCE = 3000; // a restart of the server or a short gap in the network is not worth a word
const AGAIN = 5000;

export interface Live {
  /** Events arrive. */
  connected: boolean;
  /** ScoutOS has been out of reach for a while. */
  lost: boolean;
  /** Try at once instead of waiting. */
  retry: () => Promise<void>;
}

/** One event stream per tab. Bursts are coalesced so a busy cycle refetches about twice a second. */
export function useLiveEvents(workspaceId: number | undefined): Live {
  const client = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [lost, setLost] = useState(false);
  const connect = useRef<() => void>(() => undefined);

  useEffect(() => {
    if (!workspaceId) return;
    let source: EventSource | undefined;
    let flushing: number | undefined;
    let giving: number | undefined;
    let trying: number | undefined;
    let missed = false;
    const pending = new Set<string>();
    const flush = () => {
      flushing = undefined;
      for (const key of pending) void client.invalidateQueries({ queryKey: [key] });
      pending.clear();
    };
    const ready = () => {
      window.clearTimeout(giving);
      giving = undefined;
      setConnected(true);
      setLost(false);
      if (missed) void client.invalidateQueries(); // nobody told this tab what happened in between
      missed = false;
    };
    const failed = () => {
      setConnected(false);
      missed = true;
      giving ??= window.setTimeout(() => setLost(true), PATIENCE);
      // The browser tries again by itself after a broken connection, but not after an answer such as "502".
      if (source?.readyState !== EventSource.CLOSED) return;
      window.clearTimeout(trying);
      trying = window.setTimeout(open, AGAIN);
    };
    const open = () => {
      window.clearTimeout(trying);
      source?.close();
      source = new EventSource("/api/events");
      source.addEventListener("ready", ready);
      source.onerror = failed;
      for (const [event, keys] of Object.entries(STALE)) {
        source.addEventListener(event, (message: MessageEvent<string>) => {
          const group = listeners.get(event);
          if (group?.size) {
            const data = JSON.parse(message.data) as never;
            group.forEach((listener) => listener(data));
          }
          if (!keys.length) return;
          keys.forEach((key) => pending.add(key));
          flushing ??= window.setTimeout(flush, 400);
        });
      }
    };
    /** Without internet, ScoutOS on the same computer or network is still there. So ask it, not the browser. */
    const offline = () =>
      void reachable().then((here) => {
        if (here) return;
        missed = true;
        setConnected(false);
        setLost(true);
      });
    open();
    connect.current = open;
    addEventListener("offline", offline);
    addEventListener("online", open);
    return () => {
      source?.close();
      for (const timer of [flushing, giving, trying]) window.clearTimeout(timer);
      removeEventListener("offline", offline);
      removeEventListener("online", open);
      setConnected(false);
    };
  }, [client, workspaceId]);

  const retry = useCallback(async () => {
    if (!(await reachable())) return;
    setLost(false);
    connect.current();
    await client.invalidateQueries();
  }, [client]);
  return { connected, lost, retry };
}
