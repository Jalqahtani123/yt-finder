import { useCallback, useEffect, useRef, useState } from "react";
import type { AiCursor, BrowserStatus, BrowserStep, BrowserSummary } from "./types";

export interface LiveState {
  status: BrowserStatus;
  url: string;
  steps: BrowserStep[];
  findings: BrowserSummary["findings"];
  error: string;
}

/** Live page pictures and agent state over one WebSocket. Reconnects until the session ends (code 4410). */
export function useLiveBrowser(id: number | undefined, onEnd: () => void) {
  const [state, setState] = useState<LiveState>();
  const [frame, setFrame] = useState<string>();
  const [cursor, setCursor] = useState<AiCursor>();
  const socket = useRef<WebSocket | null>(null);
  const ended = useRef(onEnd);
  useEffect(() => {
    ended.current = onEnd;
  });

  useEffect(() => {
    if (id === undefined) return;
    let closed = false;
    let timer = 0;
    let shown: string | undefined;
    const connect = () => {
      const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/browser/sessions/${id}/ws`);
      ws.binaryType = "blob";
      socket.current = ws;
      ws.onmessage = (event: MessageEvent<string | Blob>) => {
        if (typeof event.data === "string") {
          const message = JSON.parse(event.data) as ({ type: "state" } & LiveState) | ({ type: "cursor" } & AiCursor);
          return message.type === "cursor" ? setCursor(message) : setState(message);
        }
        const next = URL.createObjectURL(event.data.slice(0, event.data.size, "image/jpeg"));
        if (shown) URL.revokeObjectURL(shown);
        shown = next;
        setFrame(next);
      };
      ws.onclose = (event) => {
        if (closed) return;
        if (event.code >= 4400) ended.current();
        else timer = window.setTimeout(connect, 1500);
      };
    };
    connect();
    return () => {
      closed = true;
      window.clearTimeout(timer);
      socket.current?.close();
      if (shown) URL.revokeObjectURL(shown);
      setState(undefined);
      setFrame(undefined);
      setCursor(undefined);
    };
  }, [id]);

  const send = useCallback((event: Record<string, unknown>) => {
    if (socket.current?.readyState === WebSocket.OPEN) socket.current.send(JSON.stringify(event));
  }, []);
  return { state, frame, cursor, send };
}
