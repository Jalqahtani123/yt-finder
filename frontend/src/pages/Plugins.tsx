import { useQueryClient } from "@tanstack/react-query";
import { Database, FileDown, Gauge, Map as MapIcon, Play, Plus, Settings2, ShieldCheck, ShieldAlert, Sparkles, Zap, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Permissions } from "../components/Permissions";
import { RunDialog, RunRow, ServiceNotice } from "../components/RunDialog";
import { SchemaForm } from "../components/SchemaForm";
import { PageHeader } from "../components/Shell";
import { Badge, Button, Empty, LoadError, Modal, PageSkeleton, Panel, Switch } from "../components/ui";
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
  { id: "enricher", icon: Sparkles },
  { id: "scorer", icon: Gauge },
  { id: "action", icon: Zap },
  { id: "exporter", icon: FileDown },
];
const HEALTH = { ready: "good", needs_setup: "warn", error: "bad", broken: "bad", off: "neutral" } as const;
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
      toast(result.message, result.ok ? "good" : "bad");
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
            <ol className="grid gap-3 text-[13px]">
              {plugin.guide.map((step, index) => (
                <li key={step} className="flex gap-2.5">
                  <span className="mt-px font-mono text-xs text-faint">{index + 1}</span>
                  <span className="min-w-0 break-words">{step}</span>
                </li>
              ))}
            </ol>
          )}
          {plugin.permissions.length > 0 && (
            <div>
              <h3 className="mb-2.5 text-[13px] font-semibold">{t("plugins.installer.wants")}</h3>
              <Permissions plugin={plugin} explain />
            </div>
          )}
        </section>
        <div className="grid content-start gap-4">
          <ServiceNotice plugin={plugin} />
          {plugin.connection && (
            <p className="text-[13px]">
              {plugin.connection !== "youtube" && <span className="text-muted">{t("plugins.sharedSwitch")} </span>}
              <Link to={`/integrations?open=${plugin.connection}`} className="text-accent hover:underline">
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
                {plugin.permissions.includes("secrets") && <span className="text-[13px] text-muted">{t("onboarding.keyStored")}</span>}
              </div>
            </SchemaForm>
          ) : (
            <div className="flex flex-wrap items-center gap-3">
              <Button busy={busy} onClick={() => void test()}>
                {t("plugins.test")}
              </Button>
              {!plugin.connection && <span className="text-[13px] text-muted">{t("plugins.noSettings")}</span>}
            </div>
          )}
          {plugin.message && <p className={plugin.health === "error" ? "text-[13px] text-bad" : "text-[13px] text-muted"}>{plugin.message}</p>}
          {!plugin.builtin && (
            <div className="grid gap-3 border-t border-line pt-4 text-[13px]">
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-muted">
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
  const isAdmin = useCan("ADMIN");
  const canReview = useCan("REVIEWER");
  const change = useChange("plugins", "entities", "settings");
  return (
    <li className="flex flex-col gap-3 bg-surface p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-medium">{plugin.name}</h3>
          <p className="text-xs text-faint">{plugin.builtin ? t("plugins.builtin") : t("plugins.by", { version: plugin.version, author: plugin.author || t("common.unknown") })}</p>
        </div>
        <div className="flex shrink-0 items-center gap-2.5">
          <Badge tone={HEALTH[plugin.health]}>{t(`plugins.health.${plugin.health}`)}</Badge>
          {isAdmin && plugin.health !== "broken" && (
            <Switch checked={plugin.enabled} disabled={change.isPending} label={t("plugins.enabled", { name: plugin.name })} onChange={(enabled) => change.mutate(() => api.patch(`/plugins/${plugin.id}`, { enabled }))} />
          )}
        </div>
      </div>
      <p className="text-[13px] text-muted">{plugin.description}</p>
      {["needs_setup", "error", "broken"].includes(plugin.health) && <p className={plugin.health === "needs_setup" ? "text-[13px] text-warn" : "text-[13px] text-bad"}>{plugin.message}</p>}
      <Permissions plugin={plugin} />
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
        {canReview && canRun(plugin) && (
          <Button size="sm" icon={<Play className="size-3.5" />} disabled={plugin.health === "needs_setup"} onClick={onRun}>
            {t("plugins.run")}
          </Button>
        )}
        {isAdmin && (
          <Button size="sm" variant="ghost" icon={<Settings2 className="size-3.5" />} onClick={onOpen}>
            {t("plugins.configure")}
          </Button>
        )}
        {!!plugin.latency_ms && plugin.tested && <span className="ml-auto font-mono text-xs text-faint">{plugin.latency_ms} ms</span>}
        {!plugin.tested && plugin.last_checked_at && <span className="ml-auto text-xs text-faint">{ago(plugin.last_checked_at)}</span>}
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
  return (
    <>
      <PageHeader
        title={t("plugins.title")}
        lead={t("plugins.lead")}
        actions={
          isAdmin && (
            <Button variant="primary" icon={<Plus className="size-4" />} onClick={() => setInstalling(true)}>
              {t("plugins.install")}
            </Button>
          )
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
                  <Icon className="size-4 text-faint" aria-hidden /> {t(`plugins.categories.${id}`)}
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
          <p className="flex gap-2.5 text-[13px] text-muted">
            {data.isolated ? <ShieldCheck className="mt-0.5 size-4 shrink-0 text-good" aria-hidden /> : <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />}
            {t(data.isolated ? "plugins.isolated" : "plugins.notIsolated")}
          </p>
        </div>
        <Panel flush title={t("plugins.recent")}>
          {runs.data?.length ? (
            <ul className="scroll-slim max-h-[36rem] overflow-y-auto">
              {runs.data.slice(0, 20).map((run) => (
                <RunRow key={run.id} run={run} plugin={find(run.plugin_id)} />
              ))}
            </ul>
          ) : (
            <Empty art="radar" title={t("plugins.noRuns")}>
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

