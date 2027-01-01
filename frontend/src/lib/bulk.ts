import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "./api";
import { whole } from "./format";
import { t } from "./i18n";
import { idOf, pathOf, type LeadPath } from "./lead";
import { toast, toastError } from "./toast";
import type { LeadTag } from "./types";

interface Outcome {
  succeeded: number[];
  skipped: { id: number; title: string; reason: string }[];
  undo_token: string;
}
interface Change {
  action: "approve" | "reject" | "ban" | "tag";
  reason?: string;
  note?: string;
  tag?: string;
}

const TOUCHED = ["creators", "entities", "dashboard", "learning", "outreach", "badges", "tags"];
const LIMIT = 200;
/** The first of the reasons, to go inside a sentence. */
const because = (left: Outcome["skipped"]) => (left.length ? left[0].reason.charAt(0).toLowerCase() + left[0].reason.slice(1) : "");

export interface Bulk {
  refs: string[];
  busy: boolean;
  /** What is being asked before something happens. */
  asking: "reject" | "tag" | null;
  ask: (what: Bulk["asking"]) => void;
  approve: () => void;
  reject: (why: { action: "reject" | "ban"; reason: string; note: string }) => void;
  tag: (tag: LeadTag) => void;
}

/** One change for many leads. What cannot be changed is left and named; the rest goes through, and can be undone together. */
export function useBulk(refs: string[], onDone: () => void): Bulk {
  const client = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [asking, ask] = useState<Bulk["asking"]>(null);
  const refresh = () => TOUCHED.forEach((key) => void client.invalidateQueries({ queryKey: [key] }));

  const undo = async (tokens: string[], count: number) => {
    try {
      const results = await Promise.all(tokens.map((token) => api.post<Outcome>("/bulk-undo", { token })));
      const left = results.flatMap((result) => result.skipped);
      if (left.length) toast(t("queue.select.left", { done: t("queue.select.undone", { count: whole(count - left.length) }), count: left.length, reason: because(left) }), "info");
      else toast(t("queue.select.undone", { count: whole(count) }), "info");
    } catch (error) {
      toastError(error);
    } finally {
      refresh(); // also after a failure, so the list shows what is really there
    }
  };

  const run = async (change: Change, say: (count: string) => string) => {
    if (busy || !refs.length) return;
    ask(null);
    setBusy(true);
    try {
      const requests: [LeadPath, number[]][] = [];
      for (const path of ["creators", "entities"] as const) {
        const ids = refs.filter((ref) => pathOf(ref) === path).map((ref) => Number(idOf(ref)));
        for (let at = 0; at < ids.length; at += LIMIT) requests.push([path, ids.slice(at, at + LIMIT)]);
      }
      const results: Outcome[] = [];
      for (const [path, ids] of requests) results.push(await api.post<Outcome>(`/${path}/bulk-action`, { ids, ...change })); // one after the other, as each holds the database for a moment
      const done = results.flatMap((result) => result.succeeded).length;
      const left = results.flatMap((result) => result.skipped);
      const tokens = results.map((result) => result.undo_token).filter(Boolean);
      const message = say(whole(done));
      const text = !done ? t("queue.select.nothing", { reason: because(left) }) : left.length ? t("queue.select.left", { done: message, count: left.length, reason: because(left) }) : message;
      toast(text, done ? "positive" : "danger", tokens.length ? { label: t("common.undo"), run: () => undo(tokens, done) } : undefined);
      if (done) onDone();
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
      refresh();
    }
  };
  return {
    refs,
    busy,
    asking,
    ask,
    approve: () => void run({ action: "approve" }, (count) => t("queue.select.approved", { count })),
    reject: (why) => void run(why, (count) => t(why.action === "ban" ? "queue.select.banned" : "queue.select.rejected", { count })),
    tag: (tag) => void run({ action: "tag", tag: tag.slug }, (count) => t("queue.select.tagged", { count, tag: tag.name })),
  };
}
