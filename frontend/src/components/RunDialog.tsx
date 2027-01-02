import { CircleAlert, CircleCheck, CircleSlash, ExternalLink, Info, LoaderCircle, Play } from "lucide-react";
import { Link } from "react-router";
import { api } from "../lib/api";
import { humanize } from "../lib/entities";
import { ago } from "../lib/format";
import { t } from "../lib/i18n";
import { isActive, useStartRun } from "../lib/plugins";
import { useCan } from "../lib/session";
import { toastError } from "../lib/toast";
import type { PluginItem, PluginRun } from "../lib/types";
import { BusyRun, isBusy } from "./BusyRun";
import { DuplicatePill } from "./DuplicateBanner";
import { SchemaForm } from "./SchemaForm";
import { Modal } from "./Dialog";
import { Button } from "./ui";

/** Terms of a service the plugin uses. Shown wherever it can be started. */
export function ServiceNotice({ plugin }: { plugin: PluginItem }) {
  if (!plugin.notice) return null;
  return (
    <div className="flex gap-2.5 rounded-md bg-warning-soft px-3 py-2.5 text-sm">
      <Info className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <p>
        {plugin.notice}{" "}
        {plugin.notice_url && (
          <a href={plugin.notice_url} target="_blank" rel="noreferrer" className="link">
            {t("plugins.readTerms")} <ExternalLink className="inline size-3" aria-hidden />
          </a>
        )}
      </p>
    </div>
  );
}

export function RunDialog({ plugin, onClose, onStarted }: { plugin: PluginItem; onClose: () => void; onStarted?: (id: number) => void }) {
  const start = useStartRun((id) => {
    onStarted?.(id);
    onClose();
  });
  const schema = plugin.input_schema ?? { properties: {} };
  // The map fills these in. Here a place name is easier.
  const hidden = "location" in schema.properties ? ["lat", "lng"] : [];
  return (
    <Modal
      open
      onClose={onClose}
      title={t("plugins.runTitle", { name: plugin.name })}
      footer={
        <>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="submit" form="plugin-run" variant="primary" icon={<Play className="size-4" />} busy={start.isPending}>
            {t("plugins.run")}
          </Button>
        </>
      }
    >
      <SchemaForm id="plugin-run" schema={schema} hidden={hidden} onSubmit={(values) => start.mutate({ id: plugin.id, values })}>
        {!Object.keys(schema.properties).length && <p className="text-ink-secondary">{t("plugins.noInput")}</p>}
        <ServiceNotice plugin={plugin} />
      </SchemaForm>
    </Modal>
  );
}

const ICON = {
  queued: <LoaderCircle className="size-4 text-ink-muted" />,
  running: <LoaderCircle className="size-4 animate-spin text-accent" />,
  done: <CircleCheck className="size-4 text-positive" />,
  failed: <CircleAlert className="size-4 text-danger" />,
  stopped: <CircleSlash className="size-4 text-ink-muted" />,
};

export function RunRow({ run, plugin, recent }: { run: PluginRun; plugin?: PluginItem; recent?: boolean }) {
  const allowed = useCan("REVIEWER");
  const type = run.entity_type ?? plugin?.entity_schema?.entity_type ?? "custom";
  const reviewed = (run.approved ?? 0) + (run.rejected ?? 0);
  if (recent && isBusy(run))
    return (
      <li className="border-t border-line p-2">
        <BusyRun run={run} name={plugin?.name} />
      </li>
    );
  return (
    <li className="flex items-start gap-2.5 border-t border-line row">
      <span className="mt-0.5 shrink-0" title={t(`plugins.runStatus.${run.status}`)}>
        {ICON[run.status]}
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate">
          <span className="font-medium">{plugin?.name ?? humanize(run.plugin_id)}</span>
          {run.goal && <span className="text-ink-secondary"> · {run.goal.replace(/_/g, " ")}</span>}
        </p>
        <p className="break-words text-ink-secondary" aria-live="polite">
          {run.message || t(`plugins.runStatus.${run.status}`)}
          {reviewed > 0 && ` · ${t("plugins.winRate", { percent: Math.round((100 * (run.approved ?? 0)) / reviewed), count: reviewed })}`}
        </p>
        {recent && run.status === "done" && run.queued > 0 && type !== "creator" && (
          <p className="mt-1">
            <DuplicatePill query={`run_id=${run.id}`} text={(count) => t("duplicates.fromRun", { count })} />
          </p>
        )}
      </div>
      {isActive(run) && allowed ? (
        <Button size="sm" variant="ghost" onClick={() => void api.post(`/plugins/runs/${run.id}/cancel`).catch(toastError)}>
          {t("plugins.stop")}
        </Button>
      ) : (
        <span className="flex shrink-0 flex-col items-end">
          <span className="text-ink-muted">{ago(run.created_at)}</span>
          {run.queued > 0 && (
            <Link to={type === "creator" ? "/queue" : `/queue?type=${type}`} className="text-accent hover:underline">
              {t("plugins.review")}
            </Link>
          )}
        </span>
      )}
    </li>
  );
}
