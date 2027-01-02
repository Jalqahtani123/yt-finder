import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpCircle, ExternalLink, RefreshCw, X } from "lucide-react";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { api } from "../lib/api";
import { ago } from "../lib/format";
import { t } from "../lib/i18n";
import { useCan } from "../lib/session";
import { toastError } from "../lib/toast";
import type { UpdateStatus } from "../lib/types";
import { Bar, Button, IconButton, Panel } from "./ui";

const PAGE = "/settings/health";
const HIDDEN = "scoutos-update-hidden";
const working = (data?: UpdateStatus) => !!data && ["backing_up", "checking", "downloading", "installing"].includes(data.progress.state);

const useUpdates = (enabled = true) =>
  useQuery({
    queryKey: ["updates"],
    queryFn: () => api.get<UpdateStatus>("/updates"),
    enabled,
    retry: false,
    staleTime: 60 * 60_000,
    refetchInterval: (query) => (working(query.state.data) ? 700 : 6 * 60 * 60_000),
  });

export function UpdateBanner() {
  const { data } = useUpdates(useCan("ADMIN"));
  const { pathname } = useLocation();
  const [hidden, setHidden] = useState(() => localStorage.getItem(HIDDEN));
  if (!data?.available || hidden === data.latest || pathname === PAGE) return null;
  return (
    <div role="status" className="flex items-center gap-2 border-b border-line bg-accent-soft py-1 pe-2 ps-3 text-sm sm:ps-5">
      <ArrowUpCircle className="size-4 shrink-0 text-accent" aria-hidden />
      <span className="min-w-0">
        {t("settings.updates.banner", { version: data.latest })}{" "}
        <Link to={PAGE} className="font-medium text-accent hover:underline">
          {t("settings.updates.see")}
        </Link>
      </span>
      <IconButton
        className="ms-auto"
        label={t("settings.updates.hide")}
        onClick={() => {
          localStorage.setItem(HIDDEN, data.latest);
          setHidden(data.latest);
        }}
      >
        <X className="size-4" />
      </IconButton>
    </div>
  );
}

export function UpdatesPanel() {
  const client = useQueryClient();
  const { data } = useUpdates();
  const ask = useMutation({
    mutationFn: (action: "check" | "install") => api.post<UpdateStatus>(`/updates/${action}`),
    onSuccess: (next) => client.setQueryData(["updates"], next),
    onError: toastError,
  });
  const busy = working(data);
  const state = data?.progress.state;
  const line = !data?.checked_at ? "" : data.available ? t("settings.updates.available", { version: data.latest }) : data.latest ? t("settings.updates.newest") : data.error ? "" : t("settings.updates.unreleased");
  return (
    <Panel
      title={t("settings.updates.title")}
      hint={data?.checked_at ? t("settings.updates.checked", { when: ago(data.checked_at) }) : undefined}
      actions={
        <Button size="sm" icon={<RefreshCw className="size-4" />} busy={ask.isPending && ask.variables === "check"} disabled={busy} onClick={() => ask.mutate("check")}>
          {t("settings.updates.check")}
        </Button>
      }
    >
      <div className="grid gap-3 text-sm" aria-live="polite">
        <p>
          {data && t("settings.updates.version", { version: data.current })} {line && <span className={data?.available ? "font-medium" : "text-ink-secondary"}>{line}</span>}{" "}
          {data?.available && data.url && (
            <a href={data.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
              {t("settings.updates.notes")} <ExternalLink className="size-3.5" aria-hidden />
            </a>
          )}
        </p>
        {data?.error && <p className="text-warning">{data.error}</p>}
        {data?.available && data.method !== "desktop" && (
          <div className="grid gap-2">
            <p>{t(data.commands.length > 1 ? "settings.updates.commandImage" : "settings.updates.command")}</p>
            {data.commands.map((command) => (
              <code key={command} className="block overflow-x-auto rounded-md bg-sunken px-3 py-2 font-mono text-xs">
                {command}
              </code>
            ))}
            {data.commands.some((command) => command.endsWith(".sh")) && <p className="text-ink-secondary">{t("settings.updates.windows")}</p>}
          </div>
        )}
        {data?.available && data.method === "desktop" && !busy && (
          <div>
            {data.can_install ? (
              <Button variant="primary" busy={ask.isPending && ask.variables === "install"} onClick={() => ask.mutate("install")}>
                {t("settings.updates.install")}
              </Button>
            ) : (
              <a href={data.url} target="_blank" rel="noreferrer" className="font-medium text-accent hover:underline">
                {t("settings.updates.download")}
              </a>
            )}
          </div>
        )}
        {data && state && (busy || state === "current") && (
          <div role="status">
            {t(`settings.updates.progress.${state as "checking"}`)}
            {data.progress.percent !== null && ` ${data.progress.percent}%`}
            {(state === "downloading" || state === "installing") && (
              <div role="progressbar" aria-label={t("settings.updates.title")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={state === "installing" ? 100 : (data.progress.percent ?? 0)}>
                <Bar className="mt-2" tone={state === "installing" ? "positive" : "accent"} share={state === "installing" ? 1 : (data.progress.percent ?? 0) / 100} />
              </div>
            )}
          </div>
        )}
        {state === "failed" && <p className="text-danger">{data?.progress.message}</p>}
        {data?.available && <p className="text-ink-secondary">{t("settings.updates.safe")}</p>}
      </div>
    </Panel>
  );
}
