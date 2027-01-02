import { useNow } from "../hooks/useNow";
import { humanize } from "../lib/entities";
import { t } from "../lib/i18n";
import { useStartRun } from "../lib/plugins";
import type { PluginRun } from "../lib/types";
import { Needs } from "./Needs";
import { Trouble } from "./Trouble";
import { Button } from "./ui";

const BREAK = 120_000; // what the public map servers ask for after they said no
const FRESH = 30 * 60_000;
const endOf = (run: PluginRun) => new Date(run.ended_at ?? run.created_at).getTime();

/** A failure from a while ago is history, and not something to act on. */
export const isBusy = (run: PluginRun | undefined, now = Date.now()) => run?.problem === "busy" && now - endOf(run) < FRESH;

/** A public server asked for a break. The same search can be started again once it is over. */
export function BusyRun({ run, name }: { run: PluginRun; name?: string }) {
  const until = endOf(run) + BREAK;
  const waiting = useNow(until) < until;
  const start = useStartRun();
  return (
    <Trouble kind="busy" name={name ?? humanize(run.plugin_id)} until={waiting ? until : null}>
      <Needs role="REVIEWER">
        <Button size="sm" disabled={waiting} busy={start.isPending} onClick={() => start.mutate({ id: run.plugin_id, values: run.input, goal: run.goal, trigger: run.trigger === "map" ? "map" : "manual" })}>
          {t("common.retry")}
        </Button>
      </Needs>
    </Trouble>
  );
}
