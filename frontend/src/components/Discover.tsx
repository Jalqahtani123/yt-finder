import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { canRun, isActive, usePlugins, useRuns } from "../lib/plugins";
import { useCan, useWorkspace } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import { RunDialog, RunRow } from "./RunDialog";
import { Button, Input } from "./ui";

/** Describe what to find in plain words, or start one finder. */
export function Discover() {
  const client = useQueryClient();
  const allowed = useCan("REVIEWER");
  const demo = useWorkspace()?.is_demo;
  const [goal, setGoal] = useState("");
  const [opened, setOpened] = useState<string | null>(null);
  const plugins = usePlugins().data?.items ?? [];
  const runs = useRuns().data ?? [];
  const { data: state } = useQuery({ queryKey: ["discover"], queryFn: () => api.get<{ ready: boolean; ai: boolean; tools: string[] }>("/discover"), enabled: allowed });
  const start = useMutation({
    mutationFn: () => api.post("/discover", { goal }),
    onSuccess: () => {
      setGoal("");
      toast(t("mcp.discover.started"), "info");
      void client.invalidateQueries({ queryKey: ["plugin-runs"] });
    },
    onError: toastError,
  });
  if (!allowed || !state) return null;
  const finders = plugins.filter((plugin) => canRun(plugin) && plugin.health !== "needs_setup");
  const active = runs.filter(isActive);
  const running = finders.find((plugin) => plugin.id === opened);
  return (
    <section aria-label={t("mcp.discover.title")} className="rounded-lg border border-line bg-surface">
      <div className="grid gap-3 p-(--card-p)">
        {state.ready ? (
          <form
            className="flex gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              start.mutate();
            }}
          >
            <Input value={goal} minLength={3} maxLength={500} required aria-label={t("mcp.discover.label")} placeholder={t("mcp.discover.placeholder")} onChange={(event) => setGoal(event.target.value)} />
            <Button type="submit" variant="primary" icon={<Search className="size-4" />} busy={start.isPending}>
              {t("mcp.discover.go")}
            </Button>
          </form>
        ) : null}
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-ink-secondary">
            {state.ready ? (
              t("mcp.discover.orRun")
            ) : demo ? (
              t("mcp.discover.demo")
            ) : (
              <>
                <Link to="/integrations" className="text-accent hover:underline">
                  {t("mcp.discover.connectAi")}
                </Link>{" "}
                {t("mcp.discover.noAi")}
              </>
            )}
          </span>
          {finders.map((plugin) => (
            <Button key={plugin.id} size="sm" onClick={() => setOpened(plugin.id)}>
              {plugin.name}
            </Button>
          ))}
        </div>
      </div>
      {active.length > 0 && (
        <ul>
          {active.map((run) => (
            <RunRow key={run.id} run={run} plugin={plugins.find((plugin) => plugin.id === run.plugin_id)} />
          ))}
        </ul>
      )}
      {running && <RunDialog key={running.id} plugin={running} onClose={() => setOpened(null)} />}
    </section>
  );
}
