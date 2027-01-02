import { useQueryClient } from "@tanstack/react-query";
import { Database, FileDown, Gauge, Map as MapIcon, Play, Plus, Settings2, ShieldCheck, ShieldAlert, ListPlus, SquareMousePointer, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Permissions } from "../components/Permissions";
import { LimitsButton } from "../components/QuotaStrip";
import { RunDialog, RunRow, ServiceNotice } from "../components/RunDialog";
import { SchemaForm } from "../components/SchemaForm";
import { PageHeader } from "../components/Shell";
import { Modal } from "../components/Dialog";
import { Empty, LoadError } from "../components/Empty";
import { Badge, Button, PageSkeleton, Panel, Switch } from "../components/ui";
import { Needs } from "../components/Needs";
import { api } from "../lib/api";
import { ago } from "../lib/format";
import { t } from "../lib/i18n";
import { canRun, usePlugins, useRuns } from "../lib/plugins";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { PluginItem } from "../lib/types";
import { useChange } from "../lib/useChange";
import { InstallDialog } from "./plugins/InstallDialog";

const CATEGORIES: { id: PluginItem["category"]; icon: LucideIcon }[] = [
  { id: "map_layer", icon: MapIcon },
  { id: "source", icon: Database },
  { id: "enricher", icon: ListPlus },
  { id: "scorer", icon: Gauge },
  { id: "action", icon: SquareMousePointer },
  { id: "exporter", icon: FileDown },
];
const HEALTH = { ready: "positive", needs_setup: "warning", error: "danger", broken: "danger", off: "neutral" } as const;
function SettingsDialog({ plugin, onClose }: { plugin: PluginItem; onClose: () => void }) {
  const client = useQueryClient();
  const change = useChange("plugins", "entities");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const schema = plugin.config_schema ?? { properties: {} };
  const hasSettings = Object.keys(schema.properties).length > 0;
  const test = async (values?: Record<string, unknown>) => {
    setBusy(true);
    try {
      if (values) await api.put(`/plugins/${plugin.id}/config`, { values });
      const result = await api.post<{ ok: boolean; message: string }>(`/plugins/${plugin.id}/test`);
      toast(result.message, result.ok ? "positive" : "danger");
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["plugins"] });
    }
  };
  return (
    <Modal open wide onClose={onClose} title={plugin.name}>
      <div className="grid gap-6 md:grid-cols-[2fr_3fr]">
        <section className="grid content-start gap-5">
          {!!plugin.guide?.length && (
            <ol className="grid gap-3 text-sm">
              {plugin.guide.map((step, index) => (
                <li key={step} className="flex gap-2.5">
                  <span className="mt-px tnum text-xs text-ink-muted">{index + 1}</span>
                  <span className="min-w-0 break-words">{step}</span>
                </li>
              ))}
            </ol>
          )}
          {plugin.permissions.length > 0 && (
            <div>
              <h3 className="mb-2.5 text-sm font-semibold">{t("plugins.installer.wants")}</h3>
              <Permissions plugin={plugin} explain />
            </div>
          )}
        </section>
        <div className="grid content-start gap-(--card-gap)">
          <ServiceNotice plugin={plugin} />
          {plugin.connection && (
            <p className="text-sm">
              {plugin.connection !== "youtube" && <span className="text-ink-secondary">{t("plugins.sharedSwitch")} </span>}
              <Link to={`/integrations?open=${plugin.connection}`} className="link">
                {t("plugins.openIntegration")}
              </Link>
            </p>
          )}
          {hasSettings ? (
            <SchemaForm id="plugin-config" schema={schema} saved={plugin.values} onSubmit={(values) => void test(values)}>
              <div className="flex flex-wrap items-center gap-3">
                <Button type="submit" variant="primary" busy={busy}>
                  {t("plugins.saveAndTest")}
                </Button>
                {plugin.permissions.includes("secrets") && <span className="text-sm text-ink-secondary">{t("onboarding.keyStored")}</span>}
              </div>
            </SchemaForm>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <Button busy={busy} onClick={() => void test()}>
                {t("plugins.test")}
              </Button>
              {!plugin.connection && <span className="text-sm text-ink-secondary">{t("plugins.noSettings")}</span>}
            </div>
          )}
          {plugin.message && <p className={plugin.health === "error" ? "text-sm text-danger" : "text-sm text-ink-secondary"}>{plugin.message}</p>}
          {!plugin.builtin && (
            <div className="grid gap-3 border-t border-line pt-4 text-sm">
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-ink-secondary">
                <dt>{t("plugins.source")}</dt>
                <dd className="break-all">{plugin.source}</dd>
                <dt>{t("plugins.checksum")}</dt>
                <dd className="truncate font-mono text-xs leading-5" title={plugin.checksum}>
                  {plugin.checksum}
                </dd>
              </dl>
              {removing ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="flex-1 basis-52">{t("plugins.uninstallAsk", { name: plugin.name })}</span>
                  <Button size="sm" onClick={() => setRemoving(false)}>
                    {t("common.cancel")}
                  </Button>
                  <Button size="sm" variant="danger" busy={change.isPending} onClick={() => change.mutate(() => api.delete(`/plugins/${plugin.id}`), { onSuccess: onClose })}>
                    {t("plugins.uninstall")}
                  </Button>
                </div>
              ) : (
                <Button size="sm" variant="danger" className="justify-self-start" onClick={() => setRemoving(true)}>
                  {t("plugins.uninstall")}
                </Button>
              )}
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}

function PluginRow({ plugin, onOpen, onRun }: { plugin: PluginItem; onOpen: () => void; onRun: () => void }) {
  const change = useChange("plugins", "entities", "settings");
  return (
    <li className="relative flex flex-col gap-3 bg-surface p-(--card-p)">
      {plugin.enabled && <span aria-hidden data-enabled className="absolute inset-y-4 start-0 w-0.5 rounded-full bg-positive" />}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-medium">{plugin.name}</h3>
          <p className="text-xs text-ink-muted">{plugin.builtin ? t("plugins.builtin") : t("plugins.by", { version: plugin.version, author: plugin.author || t("common.unknown") })}</p>
        </div>
        <div className="flex shrink-0 items-center gap-2.5">
          <Badge tone={HEALTH[plugin.health]}>{t(`plugins.health.${plugin.health}`)}</Badge>
          {plugin.health !== "broken" && <Needs role="ADMIN"><Switch checked={plugin.enabled} disabled={change.isPending} label={t("plugins.enabled", { name: plugin.name })} onChange={(enabled) => change.mutate(() => api.patch(`/plugins/${plugin.id}`, { enabled }))} /></Needs>}
        </div>
      </div>
      <p className="text-sm text-ink-secondary">{plugin.description}</p>
      {plugin.id === "map-places-scout" && <p className="text-sm text-ink-muted">{t("dashboard.quota.polite")}</p>}
      {["needs_setup", "error", "broken"].includes(plugin.health) && <p className={plugin.health === "needs_setup" ? "text-sm text-warning" : "text-sm text-danger"}>{plugin.message}</p>}
      <Permissions plugin={plugin} />
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
        {canRun(plugin) && <Needs role="REVIEWER">
          <Button size="sm" icon={<Play className="size-3.5" />} disabled={plugin.health === "needs_setup"} onClick={onRun}>
            {t("plugins.run")}
          </Button>
        </Needs>}
        <Needs role="ADMIN">
          <Button size="sm" variant="ghost" icon={<Settings2 className="size-3.5" />} onClick={onOpen}>
            {t("plugins.configure")}
          </Button>
        </Needs>
        {!!plugin.latency_ms && plugin.tested && <span className="ms-auto tnum text-xs text-ink-muted">{plugin.latency_ms} ms</span>}
        {!plugin.tested && plugin.last_checked_at && <span className="ms-auto text-xs text-ink-muted">{ago(plugin.last_checked_at)}</span>}
      </div>
    </li>
  );
}

export default function Plugins() {
  const { data, error, refetch } = usePlugins();
  const runs = useRuns();
  const isAdmin = useCan("ADMIN");
  const [params, setParams] = useSearchParams();
  const [installing, setInstalling] = useState(false);
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const find = (id: string | null) => data.items.find((item) => item.id === id);
  const opened = find(params.get("open"));
  const running = find(params.get("run"));
  const first = data.items.find((item) => canRun(item) && item.health !== "needs_setup");
  return (
    <>
      <PageHeader
        title={t("plugins.title")}
        lead={t("plugins.lead")}
        actions={
          <>
            <LimitsButton />
            <Needs role="ADMIN">
              <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setInstalling(true)}>
                {t("plugins.install")}
              </Button>
            </Needs>
          </>
        }
      />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_21rem]">
        <div className="grid gap-7">
          {CATEGORIES.map(({ id, icon: Icon }) => {
            const items = data.items.filter((item) => item.category === id).sort((a, b) => Number(b.enabled) - Number(a.enabled) || a.name.localeCompare(b.name));
            if (!items.length) return null;
            return (
              <section key={id} aria-labelledby={`plugins-${id}`}>
                <h2 id={`plugins-${id}`} className="mb-3 flex items-center gap-2.5 font-semibold">
                  <Icon className="size-4 text-ink-muted" aria-hidden /> {t(`plugins.categories.${id}`)}
                </h2>
                <ul className="grid gap-px overflow-hidden rounded-lg border border-line bg-line md:grid-cols-2">
                  {items.map((item) => (
                    <PluginRow key={item.id} plugin={item} onOpen={() => setParams({ open: item.id })} onRun={() => setParams({ run: item.id })} />
                  ))}
                  {items.length % 2 === 1 && <li aria-hidden className="hidden bg-surface md:block" />}
                </ul>
              </section>
            );
          })}
          <p className="flex gap-2.5 text-sm text-ink-secondary">
            {data.isolated ? <ShieldCheck className="mt-0.5 size-4 shrink-0 text-positive" aria-hidden /> : <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />}
            {t(data.isolated ? "plugins.isolated" : "plugins.notIsolated")}
          </p>
        </div>
        <Panel flush title={t("plugins.recent")}>
          {runs.data?.length ? (
            <ul className="scroll-slim max-h-[36rem] overflow-y-auto">
              {runs.data.slice(0, 20).map((run, index) => (
                <RunRow key={run.id} run={run} plugin={find(run.plugin_id)} recent={index < 3} />
              ))}
            </ul>
          ) : (
            <Empty mark="compass-ring" title={t("plugins.noRuns")} action={first && <Needs role="REVIEWER"><Button onClick={() => setParams({ run: first.id })}>{t("queue.runFinder")}</Button></Needs>}>
              {t("plugins.noRunsHelp")}
            </Empty>
          )}
        </Panel>
      </div>
      {opened && isAdmin && <SettingsDialog key={opened.id} plugin={opened} onClose={() => setParams({})} />}
      {running && canRun(running) && <RunDialog key={running.id} plugin={running} onClose={() => setParams({})} />}
      {installing && <InstallDialog onClose={() => setInstalling(false)} />}
    </>
  );
}

