import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Pencil, Play, Plus, Trash2 } from "lucide-react";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import { ChartPanel, DailyBars, PercentLine } from "../components/charts";
import { RunRow } from "../components/RunDialog";
import { PageHeader } from "../components/Shell";
import { TypeSwitch } from "../components/TypeSwitch";
import { Modal } from "../components/Dialog";
import { Empty, LoadError } from "../components/Empty";
import { Badge, Bar, Button, Field, IconButton, Input, LinkButton, PageSkeleton, Panel, Select, Switch, Tabs, Textarea } from "../components/ui";
import { api } from "../lib/api";
import { useEntityType, useFields } from "../lib/entities";
import { ago, languageName, region, shortDay, whole } from "../lib/format";
import { t, tCode, type MessageKey } from "../lib/i18n";
import { usePlugins, useRuns } from "../lib/plugins";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { EntityKind, Example, Learning as Data, PluginRun, Rule, SearchQuery } from "../lib/types";

const CONDITIONS = {
  text: { field: "text", operator: "contains", help: "textHelp" },
  language: { field: "language", operator: "equals", help: "codeHelp" },
  country: { field: "country", operator: "equals", help: "codeHelp" },
  shorts_gt: { field: "shorts_ratio", operator: "gt", help: "percentHelp" },
  engagement_lt: { field: "engagement_rate", operator: "lt", help: "percentHelp" },
  subs_lt: { field: "subscribers", operator: "lt", help: "numberHelp" },
  subs_gt: { field: "subscribers", operator: "gt", help: "numberHelp" },
  views_lt: { field: "avg_views", operator: "lt", help: "numberHelp" },
} as const;

/** Every change on this page is one request followed by a refetch. */
function useChange() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (run: () => Promise<unknown>) => run(),
    onSuccess: () => client.invalidateQueries({ queryKey: ["learning"] }),
    onError: toastError,
  });
}

function FilterForm({ onClose }: { onClose: () => void }) {
  const change = useChange();
  const [condition, setCondition] = useState<keyof typeof CONDITIONS>("text");
  const [value, setValue] = useState("");
  const { field, operator, help } = CONDITIONS[condition];
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const pattern = condition === "language" ? value.trim().toLowerCase() : condition === "country" ? value.trim().toUpperCase() : value;
    change.mutate(() => api.post("/learning/rules", { kind: "filter", field, operator, pattern }), { onSuccess: onClose });
  };
  return (
    <Modal
      open
      onClose={onClose}
      title={t("learning.form.title")}
      footer={
        <Button type="submit" form="filter" variant="primary" busy={change.isPending} disabled={!value.trim()}>
          {t("common.add")}
        </Button>
      }
    >
      <form id="filter" className="grid gap-(--card-gap) sm:grid-cols-2" onSubmit={submit}>
        <Field label={t("learning.form.field")}>
          {(id) => (
            <Select id={id} value={condition} onChange={(event) => setCondition(event.target.value as typeof condition)}>
              {(Object.keys(CONDITIONS) as (keyof typeof CONDITIONS)[]).map((key) => (
                <option key={key} value={key}>
                  {t(`learning.form.${key}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("learning.form.value")} help={t(`learning.form.${help}`)}>
          {(id) => <Input id={id} autoFocus value={value} onChange={(event) => setValue(event.target.value)} />}
        </Field>
      </form>
    </Modal>
  );
}

type Condition = { field: string; operator: string; label: string; help?: MessageKey };

/** Filters for anything that is not a creator, built from the fields its finders declare. */
function EntityFilterForm({ type, onClose }: { type: EntityKind; onClose: () => void }) {
  const change = useChange();
  const fields = useFields(type);
  const name = (label: string, operator: string) => t(`learning.form.${operator as "contains"}`, { field: label });
  const conditions: Condition[] = [
    { field: "text", operator: "contains", label: t("learning.form.text"), help: "learning.form.textHelp" },
    ...fields.flatMap<Condition>((field) => {
      const id = `attr.${field.key}`;
      if (field.type === "number" || field.type === "rating") return [{ field: id, operator: "lt", label: name(field.label, "lt") }, { field: id, operator: "gt", label: name(field.label, "gt") }];
      return field.type === "url" || field.type === "date" ? [] : [{ field: id, operator: field.type === "tags" || field.filter ? "equals" : "contains", label: name(field.label, field.type === "tags" || field.filter ? "equals" : "contains") }];
    }),
    { field: "city", operator: "equals", label: name(t("learning.form.city"), "equals") },
    { field: "country", operator: "equals", label: t("learning.form.country"), help: "learning.form.codeHelp" },
    { field: "email", operator: "missing", label: t("learning.form.noEmail") },
    { field: "phone", operator: "missing", label: t("learning.form.noPhone") },
  ];
  const [index, setIndex] = useState(0);
  const [value, setValue] = useState("");
  const chosen = conditions[index] ?? conditions[0];
  const needsValue = chosen.operator !== "missing";
  return (
    <Modal
      open
      onClose={onClose}
      title={t("learning.form.title")}
      footer={
        <Button type="submit" form="entity-filter" variant="primary" busy={change.isPending} disabled={needsValue && !value.trim()}>
          {t("common.add")}
        </Button>
      }
    >
      <form
        id="entity-filter"
        className="grid gap-(--card-gap) sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          change.mutate(() => api.post("/learning/rules", { entity_type: type, kind: "filter", field: chosen.field, operator: chosen.operator, pattern: needsValue ? value : "" }), { onSuccess: onClose });
        }}
      >
        <Field label={t("learning.form.fieldAny")}>
          {(id) => (
            <Select id={id} value={index} onChange={(event) => setIndex(Number(event.target.value))}>
              {conditions.map((item, i) => (
                <option key={`${item.field}-${item.operator}`} value={i}>
                  {item.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {needsValue && (
          <Field label={t("learning.form.value")} help={chosen.help && t(chosen.help)}>
            {(id) => <Input id={id} value={value} onChange={(event) => setValue(event.target.value)} />}
          </Field>
        )}
      </form>
    </Modal>
  );
}

function EditForm({ rule, onClose }: { rule: Rule; onClose: () => void }) {
  const change = useChange();
  const [description, setDescription] = useState(rule.description);
  const [pattern, setPattern] = useState(rule.pattern);
  const body = { ...(description !== rule.description && { description }), ...(rule.kind === "filter" && pattern !== rule.pattern && { pattern }) };
  return (
    <Modal
      open
      onClose={onClose}
      title={t("learning.form.editTitle")}
      footer={
        <Button type="submit" form="edit-rule" variant="primary" busy={change.isPending} disabled={!description.trim() || !Object.keys(body).length}>
          {t("common.save")}
        </Button>
      }
    >
      <form
        id="edit-rule"
        className="grid gap-(--card-gap)"
        onSubmit={(event) => {
          event.preventDefault();
          change.mutate(() => api.patch(`/learning/rules/${rule.id}`, body), { onSuccess: onClose });
        }}
      >
        {rule.kind === "filter" && (
          <Field label={t("learning.form.value")}>{(id) => <Input id={id} value={pattern} onChange={(event) => setPattern(event.target.value)} />}</Field>
        )}
        <Field label={t("learning.form.description")}>
          {(id) => <Textarea id={id} rows={3} maxLength={500} value={description} onChange={(event) => setDescription(event.target.value)} />}
        </Field>
      </form>
    </Modal>
  );
}

function RuleRow({ rule, note, toggle, onEdit }: { rule: Rule; note?: ReactNode; toggle: string; onEdit: (rule: Rule) => void }) {
  const change = useChange();
  const canEdit = useCan("REVIEWER");
  const patch = (status: Rule["status"]) => change.mutate(() => api.patch(`/learning/rules/${rule.id}`, { status }));
  const suggested = rule.status === "suggested";
  return (
    <li className="flex items-center gap-3 border-t border-line row">
      {!suggested && <Switch checked={rule.status === "active"} disabled={!canEdit || change.isPending} label={`${toggle}: ${rule.description}`} onChange={(on) => patch(on ? "active" : "disabled")} />}
      <div className="min-w-0 flex-1">
        <p className="break-words">{rule.description}</p>
        {note && <p className="text-sm text-ink-secondary">{note}</p>}
      </div>
      {canEdit && suggested ? (
        <div className="flex gap-1.5">
          <Button size="sm" variant="primary" disabled={change.isPending} onClick={() => patch("active")}>
            {t("learning.filters.apply")}
          </Button>
          <Button size="sm" variant="ghost" disabled={change.isPending} onClick={() => patch("disabled")}>
            {t("learning.filters.ignore")}
          </Button>
        </div>
      ) : (
        canEdit && (
          <div className="flex">
            <IconButton label={t("common.edit")} onClick={() => onEdit(rule)}>
              <Pencil className="size-4" />
            </IconButton>
            <IconButton label={t("common.delete")} disabled={change.isPending} onClick={() => change.mutate(() => api.delete(`/learning/rules/${rule.id}`))}>
              <Trash2 className="size-4" />
            </IconButton>
          </div>
        )
      )}
    </li>
  );
}

function Rules({ data, type }: { data: Data; type: EntityKind }) {
  const creators = type === "creator";
  const change = useChange();
  const canEdit = useCan("REVIEWER");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Rule | null>(null);
  const [text, setText] = useState("");
  const suggested = data.filters.filter((rule) => rule.status === "suggested");
  const settled = data.filters.filter((rule) => rule.status !== "suggested");
  const note = (rule: Rule) =>
    [rule.source === "learned" ? t("learning.filters.learned", { count: rule.evidence_count }) : t("learning.filters.manual"), rule.hits > 0 && t("learning.filters.hits", { count: rule.hits })]
      .filter(Boolean)
      .join(" · ");
  return (
    <div className="grid items-start gap-(--card-gap) lg:grid-cols-2">
      <Panel
        flush
        title={t("learning.filters.title")}
        hint={t(creators ? "learning.filters.hint" : "learning.filters.hintAny")}
        actions={
          canEdit && (
            <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>
              {t("learning.filters.add")}
            </Button>
          )
        }
      >
        {suggested.length > 0 && (
          <div className="border-t border-line bg-accent-soft/50">
            <p className="px-4 pt-2.5 pb-1.5 text-sm font-medium text-accent">{t("learning.filters.suggested")}</p>
            <ul>{suggested.map((rule) => <RuleRow key={rule.id} rule={rule} note={note(rule)} toggle={t("learning.filters.toggle")} onEdit={setEditing} />)}</ul>
          </div>
        )}
        {data.filters.length ? (
          <ul>{settled.map((rule) => <RuleRow key={rule.id} rule={rule} note={note(rule)} toggle={t("learning.filters.toggle")} onEdit={setEditing} />)}</ul>
        ) : (
          <Empty mark="balance-rule" title={t("learning.filters.empty")} action={<LinkButton variant="primary" to={creators ? "/queue" : `/queue?type=${type}`}>{t("learning.review")}</LinkButton>}>{t("learning.filters.emptyHelp")}</Empty>
        )}
        <div className="flex items-center gap-3 border-t border-line row">
          <Switch
            checked={data.auto_apply_filters}
            disabled={!canEdit || change.isPending}
            label={t("learning.filters.auto")}
            onChange={(on) => change.mutate(() => api.put("/learning/settings", { auto_apply_filters: on }))}
          />
          {t("learning.filters.auto")}
        </div>
      </Panel>
      <Panel flush title={t("learning.guidance.title")} hint={t("learning.guidance.hint")}>
        {data.guidance.length ? (
          <ul>
            {data.guidance.map((rule) => (
              <RuleRow key={rule.id} rule={rule} note={rule.kind === "trait" ? t("learning.guidance.trait") : undefined} toggle={t("learning.guidance.toggle")} onEdit={setEditing} />
            ))}
          </ul>
        ) : (
          <p className="border-t border-line row text-ink-secondary">{t("learning.guidance.empty")}</p>
        )}
        {canEdit && (
          <form
            className="flex gap-2 border-t border-line p-(--card-p)"
            onSubmit={(event) => {
              event.preventDefault();
              change.mutate(() => api.post("/learning/rules", { entity_type: type, kind: "guidance", description: text }), { onSuccess: () => setText("") });
            }}
          >
            <Input value={text} maxLength={500} aria-label={t("learning.guidance.title")} placeholder={t(creators ? "learning.guidance.placeholder" : "learning.guidance.placeholderAny")} onChange={(event) => setText(event.target.value)} />
            <Button type="submit" disabled={!text.trim()} busy={change.isPending}>
              {t("common.add")}
            </Button>
          </form>
        )}
      </Panel>
      {adding && (creators ? <FilterForm onClose={() => setAdding(false)} /> : <EntityFilterForm type={type} onClose={() => setAdding(false)} />)}
      {editing && <EditForm rule={editing} onClose={() => setEditing(null)} />}
    </div>
  );
}

const QUERY_TONE = { boosted: "positive", active: "neutral", paused: "warning", retired: "danger" } as const;

function Searches({ queries }: { queries: SearchQuery[] }) {
  const change = useChange();
  const canEdit = useCan("REVIEWER");
  const [text, setText] = useState("");
  const field = useRef<HTMLInputElement>(null);
  return (
    <Panel flush title={t("learning.searches.title")} hint={t("learning.searches.hint")}>
      {canEdit && (
        <form
          className="flex max-w-lg gap-2 px-4 pb-4"
          onSubmit={(event) => {
            event.preventDefault();
            change.mutate(() => api.post("/learning/queries", { text }), {
              onSuccess: () => {
                setText("");
                toast(t("common.saved"));
              },
            });
          }}
        >
          <input ref={field} className="control" value={text} maxLength={200} aria-label={t("learning.searches.add")} placeholder={t("learning.searches.placeholder")} onChange={(event) => setText(event.target.value)} />
          <Button type="submit" busy={change.isPending} disabled={text.trim().length < 2}>
            {t("learning.searches.add")}
          </Button>
        </form>
      )}
      {queries.length ? (
        <div className="scroll-slim overflow-x-auto">
          <table className="w-full min-w-[42rem] text-base">
            <thead>
              <tr className="border-y border-line text-start text-sm text-ink-secondary [&>th]:px-(--row-px) [&>th]:py-(--row-py) [&>th]:font-medium">
                <th>{t("learning.searches.search")}</th>
                <th className="w-52">{t("learning.searches.precision")}</th>
                <th className="text-end">{t("learning.searches.found")}</th>
                <th className="text-end">{t("learning.searches.runs")}</th>
                <th>{t("learning.searches.status")}</th>
                <th className="w-24" />
              </tr>
            </thead>
            <tbody>
              {queries.map((query) => (
                <tr key={query.id} className="border-b border-line last:border-0 [&>td]:px-(--row-px) [&>td]:py-(--row-py)">
                  <td className="font-medium">
                    {query.text}
                    {(query.region || query.language) && (
                      <span className="ms-2 text-xs font-normal text-ink-muted">{[region(query.region), languageName(query.language)].filter(Boolean).join(", ")}</span>
                    )}
                  </td>
                  <td>
                    {query.precision === null ? (
                      <span className="text-ink-muted">–</span>
                    ) : (
                      <span className="grid grid-cols-[1fr_auto] items-center gap-2.5">
                        <Bar share={query.precision / 100} />
                        <span className="tnum text-xs">
                          {query.precision.toFixed(0)}%{" "}
                          <span className="text-ink-muted" title={`${t("learning.searches.approved")} / ${t("learning.searches.rejected")}`}>
                            {query.approved}/{query.approved + query.rejected}
                          </span>
                        </span>
                      </span>
                    )}
                  </td>
                  <td className="tnum text-end">{query.found}</td>
                  <td className="tnum text-end">{query.runs}</td>
                  <td>
                    <Badge tone={QUERY_TONE[query.status]}>{t(`learning.searches.statuses.${query.status}`)}</Badge>
                  </td>
                  <td className="text-end whitespace-nowrap">
                    {canEdit && (
                      <>
                        <IconButton
                          label={t(query.status === "active" || query.status === "boosted" ? "learning.searches.pause" : "learning.searches.resume")}
                          onClick={() => change.mutate(() => api.patch(`/learning/queries/${query.id}`, { status: query.status === "active" || query.status === "boosted" ? "paused" : "active" }))}
                        >
                          {query.status === "active" || query.status === "boosted" ? <Pause className="size-4" /> : <Play className="size-4" />}
                        </IconButton>
                        <IconButton label={t("common.delete")} onClick={() => change.mutate(() => api.delete(`/learning/queries/${query.id}`))}>
                          <Trash2 className="size-4" />
                        </IconButton>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty mark="list-lines" title={t("learning.searches.empty")} action={canEdit && <Button onClick={() => field.current?.focus()}>{t("learning.searches.add")}</Button>}>{t("learning.searches.emptyHelp")}</Empty>
      )}
    </Panel>
  );
}

/** For everything but creators, each finder run is a search, ranked by how much of it was approved. */
function FinderRuns({ type }: { type: EntityKind }) {
  const { data = [] } = useRuns(`?entity_type=${type}`);
  const plugins = usePlugins().data?.items ?? [];
  const rate = (run: PluginRun) => ((run.approved ?? 0) + 1) / ((run.approved ?? 0) + (run.rejected ?? 0) + 2);
  return (
    <Panel flush title={t("learning.runs.title")} hint={t("learning.runs.hint")}>
      {data.length ? <ul>{[...data].sort((a, b) => rate(b) - rate(a)).map((run) => <RunRow key={run.id} run={run} plugin={plugins.find((plugin) => plugin.id === run.plugin_id)} />)}</ul> : <Empty mark="compass-ring" title={t("plugins.noRuns")} action={<LinkButton variant="primary" to="/plugins">{t("queue.runFinder")}</LinkButton>}>{t("plugins.noRunsHelp")}</Empty>}
    </Panel>
  );
}

function Examples({ title, items, empty, type }: { title: string; items: Example[]; empty: string; type: EntityKind }) {
  return (
    <Panel flush title={title}>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item.ref ?? item.creator_id} className="border-t border-line row">
              <Link to={item.ref ? `/queue?type=${type}&entity=${item.ref.split(":")[1]}` : `/queue?creator=${item.creator_id}`} className="font-medium hover:underline">
                {item.title}
              </Link>
              <p className="mt-0.5 text-sm text-ink-secondary">{item.line.slice(item.title.length + 2)}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="border-t border-line px-4 py-6 text-center text-sm text-ink-secondary">{empty}</p>
      )}
    </Panel>
  );
}

function Penalties({ items }: { items: Rule[] }) {
  if (!items.length)
    return (
      <Panel>
        <Empty mark="balance-rule" title={t("learning.penalties.empty")} action={<LinkButton variant="primary" to="/queue">{t("learning.review")}</LinkButton>}>{t("learning.penalties.emptyHelp")}</Empty>
      </Panel>
    );
  return (
    <Panel flush>
      <ul className="[&>li:first-child]:border-0">
        {items.map((rule) => (
          <li key={rule.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line row">
            <span className="min-w-0 flex-1 basis-60 break-words">{rule.description}</span>
            <Badge>{tCode(rule.entity_type === "creator" ? "queue.reasons" : "entities.reasons", rule.reason_code)}</Badge>
            <span className="w-24 text-end text-sm text-ink-muted">{ago(rule.created_at)}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

export default function Learning() {
  const [type] = useEntityType();
  const { data, error, refetch } = useQuery({ queryKey: ["learning", type], queryFn: () => api.get<Data>(`/learning?entity_type=${type}`) });
  const [chosen, setTab] = useState<"rules" | "searches" | "examples" | "penalties">("rules");
  const tab = chosen;
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const { summary, trends } = data;
  const has = (field: "avoided" | "punished") => trends.some((row) => row[field]);
  return (
    <>
      <PageHeader title={t("learning.title")} lead={t("learning.lead")} />
      <TypeSwitch counts="none" />
      <dl className="mb-4 grid grid-cols-3 gap-px overflow-hidden rounded-lg border border-line bg-line">
        {[
          [t("learning.summary.precision"), summary.precision === null ? "–" : `${summary.precision}%`],
          [t("learning.summary.punishments"), whole(summary.punishments)],
          [t("learning.summary.avoided"), whole(summary.avoided)],
        ].map(([label, value]) => (
          <div key={label} className="bg-surface row">
            <dt className="text-sm text-ink-secondary">{label}</dt>
            <dd className="text-2xl font-semibold tracking-tight tnum">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="mb-5 grid gap-(--card-gap) lg:grid-cols-3">
        <ChartPanel
          title={t("learning.charts.precision")}
          columns={[t("learning.charts.day"), t("learning.summary.precision")]}
          rows={trends.map((row) => [shortDay(row.day), row.precision === null ? "–" : `${row.precision}%`])}
          empty={trends.some((row) => row.precision !== null) ? undefined : t("learning.charts.noPrecision")}
        >
          <PercentLine data={trends.map((row) => ({ day: row.day, value: row.precision }))} series={t("learning.summary.precision")} />
        </ChartPanel>
        <ChartPanel
          title={t("learning.charts.punished")}
          columns={[t("learning.charts.day"), t("learning.charts.punishedSeries")]}
          rows={trends.map((row) => [shortDay(row.day), row.punished])}
          empty={has("punished") ? undefined : t("learning.charts.noPunished")}
        >
          <DailyBars data={trends.map((row) => ({ day: row.day, value: row.punished }))} series={t("learning.charts.punishedSeries")} />
        </ChartPanel>
        <ChartPanel
          title={t("learning.charts.avoided")}
          columns={[t("learning.charts.day"), t("learning.charts.avoidedSeries")]}
          rows={trends.map((row) => [shortDay(row.day), row.avoided])}
          empty={has("avoided") ? undefined : t("learning.charts.noAvoided")}
        >
          <DailyBars data={trends.map((row) => ({ day: row.day, value: row.avoided }))} series={t("learning.charts.avoidedSeries")} />
        </ChartPanel>
      </div>
      <div className="mb-4">
        <Tabs
          label={t("learning.tabs.label")}
          value={tab}
          onChange={setTab}
          items={[
            { id: "rules", label: t("learning.tabs.rules"), count: data.filters.length + data.guidance.length },
            { id: "searches", label: t("learning.tabs.searches"), count: type === "creator" ? data.queries.length : undefined },
            { id: "examples", label: t("learning.tabs.examples"), count: data.examples.approved.length + data.examples.rejected.length },
            { id: "penalties", label: t("learning.tabs.penalties"), count: summary.punishments },
          ]}
        />
      </div>
      {tab === "rules" && <Rules key={type} data={data} type={type} />}
      {tab === "searches" && (type === "creator" ? <Searches queries={data.queries} /> : <FinderRuns type={type} />)}
      {tab === "examples" && (
        <>
          <p className="mb-3 text-ink-secondary">{t(type === "creator" ? "learning.examples.hint" : "learning.examples.hintAny")}</p>
          <div className="grid items-start gap-(--card-gap) lg:grid-cols-2">
            <Examples title={t("learning.examples.approved")} items={data.examples.approved} empty={t(type === "creator" ? "learning.examples.emptyApproved" : "learning.examples.emptyApprovedAny")} type={type} />
            <Examples title={t("learning.examples.rejected")} items={data.examples.rejected} empty={t(type === "creator" ? "learning.examples.emptyRejected" : "learning.examples.emptyRejectedAny")} type={type} />
          </div>
        </>
      )}
      {tab === "penalties" && <Penalties items={data.penalties} />}
    </>
  );
}
