import { useEffect, useState, useSyncExternalStore } from "react";
import { ApiError } from "./api";
import { readJson, write, writeJson } from "./storage";

export type Phase = "still" | "editing" | "saving" | "saved" | "failed" | "conflict";
/** What the server has. Without an id there is nothing there yet. */
export interface Saved {
  id?: number;
  version: number;
  body: string;
}
interface Options {
  /** Where unsaved words wait if saving does not work, and the place in it for this text. */
  key: string;
  slot: string;
  saved: Saved;
  /** Save a text over what `before` is. With `over`, also over what someone else has written meanwhile. */
  store: (body: string, before: Saved, over: boolean) => Promise<Saved>;
  /** What someone else has written. */
  load: (before: Saved) => Promise<Saved>;
}

export const PAUSE = 600;
const drafts = (key: string): Record<string, unknown> => {
  const stored = readJson(key, "session");
  return typeof stored === "object" && stored !== null && !Array.isArray(stored) ? (stored as Record<string, unknown>) : {};
};

/** A text that saves itself shortly after the last key. One request at a time, and nothing typed is lost: what could
 *  not be saved stays in this tab until it can. */
export class Autosave {
  private now: { text: string; phase: Phase };
  private server: Saved;
  private running = false;
  private timer: number | undefined;
  private readonly listeners = new Set<() => void>();

  constructor(private readonly options: Options) {
    this.server = options.saved;
    const left = drafts(options.key)[options.slot];
    const text = typeof left === "string" ? left : this.server.body;
    this.now = { text, phase: text === this.server.body ? "still" : "failed" };
  }

  subscribe = (notify: () => void) => {
    this.listeners.add(notify);
    return () => this.listeners.delete(notify);
  };
  read = () => this.now;
  private show(next: Partial<Autosave["now"]>) {
    this.now = { ...this.now, ...next };
    this.listeners.forEach((notify) => notify());
  }
  private keep(text: string | null) {
    const { key, slot } = this.options;
    const all = drafts(key);
    if (text === null) delete all[slot];
    else all[slot] = text;
    if (Object.keys(all).length) writeJson(key, all, "session");
    else write(key, null, "session");
  }

  change = (text: string) => {
    this.show({ text, phase: "editing" });
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.save(), PAUSE);
  };

  save = async (over = false): Promise<void> => {
    window.clearTimeout(this.timer);
    if (this.running) return; // it looks again when it is done
    if (this.now.text === this.server.body && !over) {
      if (this.now.phase !== "saved") this.show({ phase: "still" });
      return this.keep(null);
    }
    this.running = true;
    try {
      let words: string;
      do {
        words = this.now.text;
        this.show({ phase: "saving" });
        this.server = await this.options.store(words, this.server, over);
      } while (this.now.text !== words);
      this.keep(null);
      this.show({ phase: "saved" });
    } catch (error) {
      this.keep(this.now.text);
      this.show({ phase: error instanceof ApiError && error.status === 409 ? "conflict" : "failed" });
    } finally {
      this.running = false;
    }
  };

  /** Their words instead of mine. */
  takeTheirs = async () => {
    this.server = await this.options.load(this.server);
    this.keep(null);
    this.show({ text: this.server.body, phase: "still" });
  };

  /** The page is going away, and a request may not get through any more. */
  leave = () => {
    if (this.now.text !== this.server.body) this.keep(this.now.text);
  };
}

export function useAutosave(options: Options) {
  const [saver] = useState(() => new Autosave(options));
  useEffect(() => {
    addEventListener("pagehide", saver.leave);
    return () => {
      removeEventListener("pagehide", saver.leave);
      void saver.save(); // closing the panel does not wait for the pause
    };
  }, [saver]);
  return { ...useSyncExternalStore(saver.subscribe, saver.read), change: saver.change, save: saver.save, takeTheirs: saver.takeTheirs };
}
