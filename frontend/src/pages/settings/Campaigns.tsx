import { useQuery } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { Badge, Bar, Button, Field, IconButton, Input, PageSkeleton, Panel, Select, Textarea } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { money, shortDay, whole } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan, useWorkspace } from "../../lib/session";
import type { Campaign } from "../../lib/types";
import { splitList, useChange } from "../../lib/useChange";

const TONE = { active: "positive", paused: "warning", ended: "neutral" } as const;

function Form({ campaign, onClose }: { campaign?: Campaign; onClose: () => void }) {
  const change = useChange("campaigns", "learning");
  const [form, setForm] = useState({
    name: campaign?.name ?? "",
    description: campaign?.description ?? "",
    keywords: campaign?.keywords.join("\n") ?? "",
    regions: campaign?.regions.join(", ") ?? "",
    languages: campaign?.languages.join(", ") ?? "",
    budget: String(campaign?.budget ?? 0),
    status: campaign?.status ?? "active",
    starts_on: campaign?.starts_on ?? "",
    ends_on: campaign?.ends_on ?? "",
  });
  const bind = (key: keyof typeof form) => ({ value: form[key], onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }) });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = {
      ...form,
      keywords: splitList(form.keywords),
      regions: splitList(form.regions.toUpperCase()),
      languages: splitList(form.languages.toLowerCase()),
      budget: Number(form.budget),
      starts_on: form.starts_on || null,
      ends_on: form.ends_on || null,
    };
    change.mutate(() => (campaign ? api.put(`/campaigns/${campaign.id}`, body) : api.post("/campaigns", body)), { onSuccess: onClose });
  };
  return (
    <Modal
      open
      wide
      onClose={onClose}
      title={t(campaign ? "settings.campaigns.edit" : "settings.campaigns.new")}
      footer={
        <Button type="submit" form="campaign" variant="primary" busy={change.isPending}>
          {t("common.save")}
        </Button>
      }
    >
      <form id="campaign" onSubmit={submit} className="grid gap-(--card-gap) sm:grid-cols-2">
        <Field label={t("settings.campaigns.name")}>{(id) => <Input id={id} required maxLength={120} {...bind("name")} />}</Field>
        <Field label={t("settings.campaigns.budget")}>{(id) => <Input id={id} type="number" min={0} step="any" {...bind("budget")} />}</Field>
        <div className="sm:col-span-2">
          <Field label={t("settings.campaigns.keywords")} help={t("settings.campaigns.keywordsHelp")}>
            {(id) => <Textarea id={id} {...bind("keywords")} />}
          </Field>
        </div>
        <Field label={t("settings.profile.target_regions")} help={t("settings.campaigns.inherit")}>{(id) => <Input id={id} placeholder="US, GB" {...bind("regions")} />}</Field>
        <Field label={t("settings.profile.target_languages")} help={t("settings.campaigns.inherit")}>{(id) => <Input id={id} placeholder="en" {...bind("languages")} />}</Field>
        <Field label={t("settings.campaigns.starts")}>{(id) => <Input id={id} type="date" {...bind("starts_on")} />}</Field>
        <Field label={t("settings.campaigns.ends")}>{(id) => <Input id={id} type="date" min={form.starts_on} {...bind("ends_on")} />}</Field>
        <Field label={t("settings.campaigns.status")} help={t("settings.campaigns.statusHelp")}>
          {(id) => (
            <Select id={id} {...bind("status")}>
              {(["active", "paused", "ended"] as const).map((status) => (
                <option key={status} value={status}>
                  {t(`settings.campaigns.statuses.${status}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("settings.campaigns.notes")}>{(id) => <Input id={id} maxLength={1000} {...bind("description")} />}</Field>
      </form>
    </Modal>
  );
}

export function Campaigns() {
  const canEdit = useCan("REVIEWER");
  const currency = useWorkspace()?.currency;
  const change = useChange("campaigns", "learning");
  const [editing, setEditing] = useState<Campaign | "new" | null>(null);
  const { data, error, refetch } = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<Campaign[]>("/campaigns") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  return (
    <>
      <Panel
        flush
        title={t("settings.campaigns.title")}
        hint={t("settings.campaigns.hint")}
        actions={
          canEdit && (
            <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setEditing("new")}>
              {t("settings.campaigns.new")}
            </Button>
          )
        }
      >
        {data.length ? (
          <ul>
            {data.map((item) => (
              <li key={item.id} className="border-t border-line row">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="flex flex-wrap items-center gap-2 font-medium">
                      {item.name} <Badge tone={TONE[item.status]}>{t(`settings.campaigns.statuses.${item.status}`)}</Badge>
                    </p>
                    <p className="mt-0.5 text-sm text-ink-secondary">
                      {t("settings.campaigns.summary", { searches: whole(item.searches), found: whole(item.found), approved: whole(item.approved), booked: whole(item.booked) })}
                      {item.starts_on && ` · ${shortDay(item.starts_on)}${item.ends_on ? ` to ${shortDay(item.ends_on)}` : ""}`}
                    </p>
                  </div>
                  <Needs role="REVIEWER">
                    <div className="flex">
                      <IconButton label={`${t("common.edit")} ${item.name}`} onClick={() => setEditing(item)}>
                        <Pencil className="size-4" />
                      </IconButton>
                      <IconButton label={`${t("common.delete")} ${item.name}`} onClick={() => change.mutate(() => api.delete(`/campaigns/${item.id}`))}>
                        <Trash2 className="size-4" />
                      </IconButton>
                    </div>
                  </Needs>
                </div>
                {item.budget > 0 && (
                  <div className="mt-2.5 flex items-center gap-3 text-sm">
                    <Bar className="max-w-xs flex-1" share={item.spent / item.budget} />
                    <span className="text-ink-secondary">{t("settings.campaigns.spent", { spent: money(item.spent, currency), budget: money(item.budget, currency) })}</span>
                  </div>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <Empty mark="list-lines" title={t("settings.campaigns.empty")} action={<Needs role="REVIEWER"><Button onClick={() => setEditing("new")}>{t("settings.campaigns.new")}</Button></Needs>}>{t("settings.campaigns.emptyHelp")}</Empty>
        )}
      </Panel>
      {editing && <Form campaign={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </>
  );
}
