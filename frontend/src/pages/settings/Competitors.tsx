import { useQuery } from "@tanstack/react-query";
import { Pencil, Plus, ScanSearch, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { Badge, Button, Field, IconButton, Input, PageSkeleton, Panel, Textarea } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import { toast } from "../../lib/toast";
import type { Competitor } from "../../lib/types";
import { splitList, useChange } from "../../lib/useChange";

function Form({ rival, onClose }: { rival?: Competitor; onClose: () => void }) {
  const change = useChange("competitors");
  const [name, setName] = useState(rival?.name ?? "");
  const [domains, setDomains] = useState(rival?.domains.join(", ") ?? "");
  const [keywords, setKeywords] = useState(rival?.keywords.join(", ") ?? "");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = { name, domains: splitList(domains), keywords: splitList(keywords), notes: rival?.notes ?? "", active: rival?.active ?? true };
    change.mutate(() => (rival ? api.put(`/competitors/${rival.id}`, body) : api.post("/competitors", body)), { onSuccess: onClose });
  };
  return (
    <Modal
      open
      onClose={onClose}
      title={t(rival ? "settings.competitors.edit" : "settings.competitors.new")}
      footer={
        <Button type="submit" form="rival" variant="primary" busy={change.isPending}>
          {t("common.save")}
        </Button>
      }
    >
      <form id="rival" onSubmit={submit} className="grid gap-(--card-gap)">
        <Field label={t("settings.competitors.name")}>{(id) => <Input id={id} required minLength={2} maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />}</Field>
        <Field label={t("settings.competitors.domains")} help={t("settings.competitors.domainsHelp")}>
          {(id) => <Input id={id} placeholder="rival.com, play.rival.net" value={domains} onChange={(e) => setDomains(e.target.value)} />}
        </Field>
        <Field label={t("settings.competitors.keywords")} help={t("settings.competitors.keywordsHelp")}>
          {(id) => <Textarea id={id} rows={2} placeholder="sponsored by rival, use code rival" value={keywords} onChange={(e) => setKeywords(e.target.value)} />}
        </Field>
      </form>
    </Modal>
  );
}

export function Competitors() {
  const canEdit = useCan("REVIEWER");
  const change = useChange("competitors");
  const [editing, setEditing] = useState<Competitor | "new" | null>(null);
  const { data, error, refetch } = useQuery({ queryKey: ["competitors"], queryFn: () => api.get<Competitor[]>("/competitors") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const scan = (rival: Competitor) =>
    change.mutate(async () => toast((await api.post<{ detail: string }>(`/competitors/${rival.id}/scan`)).detail, "info"));
  return (
    <>
      <Panel
        flush
        title={t("settings.competitors.title")}
        hint={t("settings.competitors.hint")}
        actions={
          canEdit && (
            <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setEditing("new")}>
              {t("settings.competitors.new")}
            </Button>
          )
        }
      >
        {data.length ? (
          <ul>
            {data.map((rival) => (
              <li key={rival.id} className="grid gap-2.5 border-t border-line row">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-medium">{rival.name}</p>
                    <p className="mt-0.5 text-sm break-words text-ink-secondary">
                      {[...rival.domains, ...rival.keywords.map((k) => `“${k}”`)].join(", ")}
                    </p>
                  </div>
                  <Needs role="REVIEWER">
                    <div className="flex">
                      <IconButton label={t("settings.competitors.scan", { name: rival.name })} disabled={change.isPending} onClick={() => scan(rival)}>
                        <ScanSearch className="size-4" />
                      </IconButton>
                      <IconButton label={`${t("common.edit")} ${rival.name}`} onClick={() => setEditing(rival)}>
                        <Pencil className="size-4" />
                      </IconButton>
                      <IconButton label={`${t("common.delete")} ${rival.name}`} onClick={() => change.mutate(() => api.delete(`/competitors/${rival.id}`))}>
                        <Trash2 className="size-4" />
                      </IconButton>
                    </div>
                  </Needs>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 text-sm">
                  <Badge tone={rival.matches ? "accent" : "neutral"}>{t("settings.competitors.matches", { count: rival.matches })}</Badge>
                  {rival.top.map((creator) => (
                    <Link key={creator.id} to={`/queue?creator=${creator.id}`} className="tap rounded border border-line px-1.5 py-0.5 text-xs hover:border-line-strong hover:text-accent max-md:px-3">
                      {creator.title}
                    </Link>
                  ))}
                  <span className="ms-auto text-xs text-ink-muted">
                    {rival.last_scanned_at ? t("settings.competitors.scanned", { when: ago(rival.last_scanned_at) }) : t("settings.competitors.never")}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <Empty mark="compass-ring" title={t("settings.competitors.empty")} action={<Needs role="REVIEWER"><Button onClick={() => setEditing("new")}>{t("settings.competitors.new")}</Button></Needs>}>
            {t("settings.competitors.emptyHelp")}
          </Empty>
        )}
      </Panel>
      {editing && <Form rival={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
