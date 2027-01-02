import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, HardDrive, TriangleAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import { api } from "../lib/api";
import { ago, bytes, dateTime } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { toast, toastError } from "../lib/toast";
import type { Diagnostics } from "../lib/types";
import { Button, Disclosure } from "./ui";

type Level = "fine" | "warning" | "danger";
const LOW = 2 ** 30;
const CRITICAL = 250 * 2 ** 20;
const SIGN = { fine: null, warning: <TriangleAlert className="size-3.5 text-warning" aria-hidden />, danger: <CircleAlert className="size-3.5 text-danger" aria-hidden /> };

const Tile = ({ name, value, title, note, level = "fine", action }: { name: string; value: string; title?: string; note: string; level?: Level; action?: ReactNode }) => (
  <div className="flex flex-col gap-0.5 bg-surface p-(--card-p)">
    <dt className="text-sm text-ink-secondary">{name}</dt>
    <dd className="flex flex-1 flex-col items-start gap-0.5">
      <span title={title} className="inline-flex items-center gap-1.5 font-semibold tnum">
        {SIGN[level]} {value}
      </span>
      <span className="text-sm text-ink-secondary">{note}</span>
      {action && <span className="mt-auto pt-1.5 text-sm">{action}</span>}
    </dd>
  </div>
);
const LINK = "tap font-medium text-accent hover:underline";

/** Eight facts about the installation, each with the one thing that can be done about it. */
export function HealthTiles({ data }: { data: Diagnostics }) {
  const client = useQueryClient();
  const [busy, setBusy] = useState("");
  const run = async (name: string, work: () => Promise<string>) => {
    setBusy(name);
    try {
      toast(await work());
    } catch (error) {
      toastError(error);
    } finally {
      setBusy("");
      for (const key of ["diagnostics", "backups"]) void client.invalidateQueries({ queryKey: [key] });
    }
  };
  const { storage, backup, plugins, scheduler, search } = data;
  const disk: Level = data.disk_free_bytes < CRITICAL ? "danger" : data.disk_free_bytes < LOW ? "warning" : "fine";
  const seconds = scheduler.age_seconds ?? 0;
  return (
    <>
      <div className="@container -mx-(--card-p) border-y border-line">
        <dl className="grid gap-px bg-line @md:grid-cols-2 @3xl:grid-cols-4">
          <Tile name={t("system.version")} value={`${data.version} · ${t(`system.modes.${data.mode}`)}`} note={t("system.started", { when: ago(data.started_at) })} action={<a href="#updates" className={LINK}>{t("system.checkUpdates")}</a>} />
          <Tile name={t("system.database")} value={bytes(storage.database)} note={storage.wal > 0 ? t("system.wal", { size: bytes(storage.wal) }) : t("system.free", { size: bytes(storage.free) })} />
          <Tile name={t("system.disk")} value={bytes(data.disk_free_bytes)} level={disk} note={t(disk === "danger" ? "system.diskCritical" : disk === "warning" ? "system.diskLow" : "system.diskFine")} />
          <Tile
            name={t("system.backup")}
            value={backup.latest ? ago(backup.latest) : t("system.never")}
            title={backup.latest ? dateTime(backup.latest) : undefined}
            level={backup.latest ? "fine" : "warning"}
            note={t("system.kept", { count: backup.count, size: bytes(backup.bytes) })}
            action={<Button size="sm" busy={busy === "backup"} onClick={() => void run("backup", () => api.post("/backups").then(() => t("system.backedUp")))}>{t("system.backUp")}</Button>}
          />
          <Tile name={t("system.key")} value={t(data.encryption_key ? "system.present" : "system.missing")} level={data.encryption_key ? "fine" : "danger"} note={t(data.encryption_key ? "system.keyFine" : "system.keyGone")} />
          <Tile name={t("system.plugins")} value={t("system.enabledOf", { enabled: plugins.enabled, installed: plugins.installed })} level={plugins.errors ? "warning" : "fine"} note={plugins.errors ? t("system.pluginErrors", { count: plugins.errors }) : t("system.pluginsFine")} action={<Link to="/plugins" className={LINK}>{t("system.openPlugins")}</Link>} />
          <Tile
            name={t("system.scheduler")}
            value={t(`system.states.${scheduler.state}`)}
            level={scheduler.state === "stalled" ? "danger" : "fine"}
            note={scheduler.state === "paused" ? t("system.pausedHelp") : scheduler.state === "stalled" ? t("system.stalledHelp", { seconds }) : scheduler.job ? t("system.working", { job: tCode("settings.health.jobNames", scheduler.job) }) : t("system.beat", { seconds })}
          />
          <Tile
            name={t("system.search")}
            value={t(search.engine === "like" ? "system.fallback" : search.ok ? "system.healthy" : "system.damaged")}
            level={search.ok ? "fine" : "warning"}
            note={search.engine === "like" ? t("system.fallbackHelp") : search.ok ? t("system.checked", { when: ago(search.checked_at) }) : t("system.damagedHelp")}
            action={search.engine === "fts5" && <Button size="sm" busy={busy === "search"} onClick={() => void run("search", () => api.post("/system/rebuild-fts").then(() => t("system.rebuilt")))}>{t("system.rebuild")}</Button>}
          />
        </dl>
      </div>
      <Disclosure className="mt-3" label={t("system.maintenance")}>
        <div className="grid justify-items-start gap-2.5 pt-2 text-sm text-ink-secondary">
          <p className="max-w-prose">{t("system.walHelp")}</p>
          <Button
            size="sm"
            icon={<HardDrive className="size-4" />}
            busy={busy === "checkpoint"}
            onClick={() =>
              void run("checkpoint", async () => {
                const { wal_before_bytes: before, wal_after_bytes: after, busy: reading } = await api.post<{ wal_before_bytes: number; wal_after_bytes: number; busy: number }>("/system/checkpoint");
                return reading ? t("system.busy") : before > after ? t("system.reclaimed", { size: bytes(before - after) }) : t("system.nothing");
              })
            }
          >
            {t("system.checkpoint")}
          </Button>
          <p className="max-w-prose">{t("system.local")}</p>
        </div>
      </Disclosure>
    </>
  );
}
