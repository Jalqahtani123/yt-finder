import { useQuery } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { Badge, Bar, Button, Field, IconButton, Input, PageSkeleton, Panel, Select, Switch } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { percent } from "../../lib/format";
import { t } from "../../lib/i18n";
import type { PitchTemplate } from "../../lib/types";
import { useChange } from "../../lib/useChange";

const KINDS = ["initial", "followup_1", "followup_2", "general"] as const;
interface Data {
  items: PitchTemplate[];
  placeholders: string[];
}

function Form({ template, placeholders, onClose }: { template?: PitchTemplate; placeholders: string[]; onClose: () => void }) {
  const change = useChange("outreach");
  const area = useRef<HTMLTextAreaElement>(null);
  const [form, setForm] = useState({ name: template?.name ?? "", kind: template?.kind ?? "initial", subject: template?.subject ?? "", body: template?.body ?? "", active: template?.active ?? true });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => (template ? api.put(`/outreach/templates/${template.id}`, form) : api.post("/outreach/templates", form)), { onSuccess: onClose });
  };
  const insert = (name: string) => {
    const at = area.current?.selectionStart ?? form.body.length;
    setForm({ ...form, body: `${form.body.slice(0, at)}{{${name}}}${form.body.slice(at)}` });
    area.current?.focus();
  };
  return (
    <Modal open wide onClose={onClose} title={t(template ? "outreach.templates.edit" : "outreach.templates.new")} footer={<Button type="submit" form="template" variant="primary" busy={change.isPending}>{t("common.save")}</Button>}>
      <form id="template" onSubmit={submit} className="grid gap-(--card-gap)">
        <div className="grid gap-(--card-gap) sm:grid-cols-2">
          <Field label={t("outreach.templates.name")}>{(id) => <Input id={id} required maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
          <Field label={t("outreach.templates.kind")}>
            {(id) => (
              <Select id={id} value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as PitchTemplate["kind"] })}>
                {KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {t(`outreach.templates.kinds.${kind}`)}
                  </option>
                ))}
              </Select>
            )}
          </Field>
        </div>
        <Field label={t("outreach.conversation.subject")}>{(id) => <Input id={id} required maxLength={300} value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} />}</Field>
        <Field label={t("outreach.conversation.message")} help={template?.sends ? t("outreach.templates.reset") : undefined}>
          {(id) => <textarea ref={area} id={id} required minLength={10} rows={11} className="control scroll-slim" value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} />}
        </Field>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-sm text-ink-secondary">{t("outreach.templates.placeholders")}</span>
          {placeholders.map((name) => (
            <button key={name} type="button" onClick={() => insert(name)} className="rounded border border-line bg-sunken px-1.5 py-0.5 font-mono text-xs text-ink-secondary hover:border-line-strong hover:text-ink">
              {name}
            </button>
          ))}
        </div>
      </form>
    </Modal>
  );
}

export function Templates() {
  const change = useChange("outreach");
  const [editing, setEditing] = useState<PitchTemplate | "new" | null>(null);
  const { data, error, refetch } = useQuery({ queryKey: ["outreach", "templates"], queryFn: () => api.get<Data>("/outreach/templates") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const contest = data.items.filter((item) => item.kind === "initial" && item.active);
  const leader = contest.toSorted((a, b) => (b.win_chance ?? 0) - (a.win_chance ?? 0))[0];
  const early = contest.some((item) => item.sends < 20);
  const verdict = contest.length > 1 && leader ? `${t("outreach.templates.leader", { name: leader.name, chance: percent(leader.win_chance ?? 0) })}${early ? ` ${t("outreach.templates.tooEarly")}` : ""}` : "";
  const rate = (value: number | null) => (value === null ? "–" : percent(value));
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="max-w-2xl text-sm text-ink-secondary">
          {t("outreach.templates.hint")} {verdict}
        </p>
        <Needs role="REVIEWER"><Button icon={<Plus className="size-4" />} onClick={() => setEditing("new")}>{t("outreach.templates.new")}</Button></Needs>
      </div>
      {!data.items.length && <Panel><Empty mark="envelope-fold" title={t("outreach.templates.empty")} action={<Needs role="REVIEWER"><Button variant="primary" onClick={() => setEditing("new")}>{t("outreach.templates.new")}</Button></Needs>}>{t("outreach.templates.emptyHelp")}</Empty></Panel>}
      {KINDS.filter((kind) => data.items.some((item) => item.kind === kind)).map((kind) => (
        <section key={kind}>
          <h2 className="mb-2 text-base font-semibold">{t(`outreach.templates.kinds.${kind}`)}</h2>
          <div className="grid gap-(--card-gap) md:grid-cols-2">
            {data.items.filter((item) => item.kind === kind).map((item) => (
              <article key={item.id} className="flex min-w-0 flex-col rounded-lg border border-line bg-surface p-(--card-p)">
                <header className="flex items-center gap-2">
                  <h3 className="min-w-0 flex-1 truncate font-medium">{item.name}</h3>
                  {!item.active && <Badge>{t("outreach.templates.paused")}</Badge>}
                  <Needs role="REVIEWER">
                    <>
                      <Switch label={`${t("outreach.templates.active")}: ${item.name}`} checked={item.active} onChange={(active) => change.mutate(() => api.put(`/outreach/templates/${item.id}`, { name: item.name, kind: item.kind, subject: item.subject, body: item.body, active }))} />
                      <IconButton label={`${t("common.edit")} ${item.name}`} onClick={() => setEditing(item)}><Pencil className="size-4" /></IconButton>
                      <IconButton label={`${t("common.delete")} ${item.name}`} onClick={() => change.mutate(() => api.delete(`/outreach/templates/${item.id}`))}><Trash2 className="size-4" /></IconButton>
                    </>
                  </Needs>
                </header>
                <p className="mt-2 text-sm font-medium">{item.subject}</p>
                <p className="mt-1 mb-4 line-clamp-5 flex-1 text-sm whitespace-pre-line text-ink-secondary">{item.body}</p>
                {kind === "initial" && (
                  <>
                    <dl className="flex gap-6 text-sm">
                      {([["sends", item.sends], ["replyRate", rate(item.reply_rate)], ["positiveRate", rate(item.positive_rate)]] as const).map(([key, value]) => (
                        <div key={key}>
                          <dt className="text-ink-secondary">{t(`outreach.templates.${key}`)}</dt>
                          <dd className="font-medium tnum">{value}</dd>
                        </div>
                      ))}
                    </dl>
                    {item.win_chance !== null && (
                      <div className="mt-3">
                        <div className="flex justify-between text-sm">
                          <span className="text-ink-secondary">{t("outreach.templates.win")}</span>
                          <span className="tnum">{percent(item.win_chance)}</span>
                        </div>
                        <Bar className="mt-1.5" share={item.win_chance} />
                      </div>
                    )}
                  </>
                )}
              </article>
            ))}
          </div>
        </section>
      ))}
      {editing && <Form template={editing === "new" ? undefined : editing} placeholders={data.placeholders} onClose={() => setEditing(null)} />}
    </>
  );
}
