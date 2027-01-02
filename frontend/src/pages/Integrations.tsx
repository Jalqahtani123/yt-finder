import { useQuery } from "@tanstack/react-query";
import { ScanText, Copy, Database, ExternalLink, LogIn, Mail, MessageSquare, Table2, type LucideIcon } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { IntegrationForm } from "../components/IntegrationForm";
import { PageHeader } from "../components/Shell";
import { Modal } from "../components/Dialog";
import { LoadError } from "../components/Empty";
import { Badge, Button, Input, PageSkeleton, Switch } from "../components/ui";
import { Needs } from "../components/Needs";
import { api } from "../lib/api";
import { ago } from "../lib/format";
import { copyText } from "../lib/copy";
import { t } from "../lib/i18n";
import { useCan } from "../lib/session";
import { toast } from "../lib/toast";
import type { IntegrationItem } from "../lib/types";
import { AgentAccess } from "./integrations/AgentAccess";
import { useChange } from "../lib/useChange";

const CATEGORIES: { id: IntegrationItem["category"]; icon: LucideIcon }[] = [
  { id: "data", icon: Database },
  { id: "ai", icon: ScanText },
  { id: "email", icon: Mail },
  { id: "chat", icon: MessageSquare },
  { id: "crm", icon: Table2 },
];

function Health({ item, testing }: { item: IntegrationItem; testing?: boolean }) {
  if (testing) return <Badge tone="accent">{t("integrations.status.testing")}</Badge>;
  if (item.configured && !item.enabled) return <Badge>{t("integrations.status.off")}</Badge>;
  if (item.oauth && item.configured && !item.signed_in_as) return <Badge tone="warning">{t("integrations.status.signIn")}</Badge>;
  if (item.status === "connected") return <Badge tone="positive">{t("integrations.status.connected")}</Badge>;
  if (item.status === "error") return <Badge tone="danger">{t("integrations.status.error")}</Badge>;
  if (item.status === "untested") return <Badge tone="warning">{t("integrations.status.untested")}</Badge>;
  return null;
}

function Setup({ item, onClose }: { item: IntegrationItem; onClose: () => void }) {
  const change = useChange("integrations", "settings");
  const signIn = () =>
    change.mutate(async () => {
      const { url } = await api.post<{ url: string }>(`/oauth/${item.id}/start`);
      window.location.assign(url);
    });
  return (
    <Modal open wide onClose={onClose} title={item.name}>
      <div className="grid gap-6 md:grid-cols-[2fr_3fr]">
        <section>
          <h3 className="mb-3 text-sm font-semibold">{t("integrations.guide")}</h3>
          <ol className="grid gap-3 text-sm">
            {item.guide.map((step, index) => (
              <li key={step} className="flex gap-2.5">
                <span className="mt-px tnum text-xs text-ink-muted">{index + 1}</span>
                <span className="min-w-0 break-words">{step}</span>
              </li>
            ))}
          </ol>
          <a href={item.docs_url} target="_blank" rel="noreferrer" className="mt-4 inline-flex items-center gap-1.5 text-sm text-accent hover:underline">
            {t("integrations.docs")} <ExternalLink className="size-3.5" />
          </a>
        </section>
        <div className="grid content-start gap-(--card-gap)">
          {item.redirect_url && (
            <div className="grid gap-1.5">
              <span className="text-sm font-medium">{t("integrations.redirect")}</span>
              <div className="flex gap-2">
                <Input readOnly value={item.redirect_url} aria-label={t("integrations.redirect")} onFocus={(e) => e.target.select()} className="font-mono text-xs" />
                <Button icon={<Copy className="size-4" />} onClick={() => void copyText(item.redirect_url)}>
                  {t("common.copy")}
                </Button>
              </div>
            </div>
          )}
          {item.from_environment && <p className="text-sm text-ink-secondary">{t("integrations.fromEnv")}</p>}
          <IntegrationForm item={item} />
          {item.oauth && item.configured && (
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
              <span className="text-sm text-ink-secondary">{item.signed_in_as ? t("integrations.signedIn", { account: item.signed_in_as }) : t("integrations.notSignedIn")}</span>
              <Button variant={item.signed_in_as ? "secondary" : "primary"} icon={<LogIn className="size-4" />} busy={change.isPending} onClick={signIn}>
                {t(item.signed_in_as ? "integrations.signInAgain" : "integrations.signIn")}
              </Button>
            </div>
          )}
          {item.status_message && (
            <p className={item.status === "error" ? "text-sm text-danger" : "text-sm text-ink-secondary"}>
              {item.status_message}
              {item.last_checked_at && ` · ${ago(item.last_checked_at)}`}
            </p>
          )}
          {item.configured && !item.from_environment && (
            <div className="flex items-center justify-between gap-3 border-t border-line pt-4">
              <label className="flex items-center gap-2.5 text-sm">
                <Switch checked={item.enabled} label={t("integrations.enabled")} onChange={(enabled) => change.mutate(() => api.patch(`/integrations/${item.id}`, { enabled }))} />
                {t("integrations.enabled")}
              </label>
              <Button variant="danger" size="sm" onClick={() => change.mutate(() => api.delete(`/integrations/${item.id}`), { onSuccess: onClose })}>
                {t("common.remove")}
              </Button>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}

function Row({ item, onOpen }: { item: IntegrationItem; onOpen: () => void }) {
  const change = useChange("integrations");
  const [testing, setTesting] = useState(false);
  const test = () => {
    setTesting(true);
    change.mutate(
      async () => {
        const result = await api.post<{ ok: boolean; message: string; latency_ms: number }>(`/integrations/${item.id}/test`);
        toast(result.message, result.ok ? "positive" : "danger");
      },
      { onSettled: () => setTesting(false) },
    );
  };
  const ready = item.configured && item.enabled && (!item.oauth || !!item.signed_in_as);
  return (
    <li className="flex flex-col gap-3 bg-surface p-(--card-p)">
      <div className="flex items-start justify-between gap-3">
        <h3 className="font-medium">{item.name}</h3>
        <div className="flex flex-wrap justify-end gap-1.5">
          {item.active && item.configured && <Badge tone="accent">{t("integrations.inUse")}</Badge>}
          <Health item={item} testing={testing} />
        </div>
      </div>
      <p className="text-sm text-ink-secondary">{item.description}</p>
      {item.status === "error" && item.enabled && <p className="text-sm text-danger">{item.status_message}</p>}
      <div className="mt-auto flex flex-wrap items-center gap-2 pt-1">
        <Needs role="ADMIN">
          <Button size="sm" onClick={onOpen}>
            {t(item.configured ? "integrations.manage" : "integrations.setUp")}
          </Button>
        </Needs>
        {ready && <Needs role="ADMIN">
          <Button size="sm" variant="ghost" busy={testing} onClick={test}>
            {t("integrations.test")}
          </Button>
        </Needs>}
        {ready && item.active === false && <Needs role="ADMIN">
          <Button size="sm" variant="ghost" onClick={() => change.mutate(() => api.post(`/integrations/${item.id}/activate`))}>
            {t("integrations.use")}
          </Button>
        </Needs>}
        {item.latency_ms !== null && item.status === "connected" && <span className="ms-auto tnum text-xs text-ink-muted">{item.latency_ms} ms</span>}
      </div>
    </li>
  );
}

export default function Integrations() {
  const { data, error, refetch } = useQuery({ queryKey: ["integrations"], queryFn: () => api.get<IntegrationItem[]>("/integrations"), refetchOnWindowFocus: true });
  const isAdmin = useCan("ADMIN");
  const [params, setParams] = useSearchParams();
  const open = data?.find((item) => item.id === params.get("open"));
  const signedIn = params.get("provider");
  const problem = params.get("error");

  useEffect(() => {
    if (!signedIn) return; // set when a sign-in page sends the browser back here
    toast(problem ?? t("integrations.signedInToast"), problem ? "danger" : "positive");
    setParams({ open: signedIn }, { replace: true });
  }, [signedIn, problem, setParams]);

  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  return (
    <>
      <PageHeader title={t("integrations.title")} lead={t("integrations.lead")} />
      <div className="grid gap-8">
        {CATEGORIES.map(({ id, icon: Icon }) => {
          const items = data.filter((item) => item.category === id);
          return (
            <section key={id} aria-labelledby={`category-${id}`}>
              <header className="mb-3 flex items-center gap-2.5">
                <Icon className="size-4 text-ink-muted" aria-hidden />
                <h2 id={`category-${id}`} className="font-semibold">
                  {t(`integrations.categories.${id}`)}
                </h2>
                <span className="text-sm text-ink-secondary max-sm:hidden">{t(`integrations.hints.${id}`)}</span>
              </header>
              <ul className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 xl:grid-cols-3">
                {items.map((item) => (
                  <Row key={item.id} item={item} onOpen={() => setParams({ open: item.id })} />
                ))}
                {items.length % 2 === 1 && <li aria-hidden className="hidden bg-surface sm:block xl:hidden" />}
                {items.length % 3 > 0 && Array.from({ length: 3 - (items.length % 3) }, (_, i) => <li key={i} aria-hidden className="hidden bg-surface xl:block" />)}
              </ul>
            </section>
          );
        })}
        {isAdmin && <AgentAccess />}
      </div>
      {open && <Setup key={open.id} item={open} onClose={() => setParams({})} />}
    </>
  );
}
