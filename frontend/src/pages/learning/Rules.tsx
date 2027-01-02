import { useQuery } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Empty } from "../../components/Empty";
import { useLeadDrawer } from "../../components/LeadDrawer";
import { Badge, Button, Disclosure, IconButton, Input, LinkButton, Panel, Skeleton, Switch, Textarea, type Tone } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { ago, shortDay, whole } from "../../lib/format";
import { t, tCode } from "../../lib/i18n";
import { formatRuleHuman } from "../../lib/rules";
import { useCan } from "../../lib/session";
import { toast } from "../../lib/toast";
import type { EntityKind, Learning as Data, Rule, RuleEvidence } from "../../lib/types";
import { useUndoable } from "../../lib/undo";
import { useChange } from "../../lib/useChange";
import { RuleEditor } from "./RuleEditor";

const sourceOf = (rule: Rule): [string, Tone] =>
  rule.status === "suggested" ? [t("learning.sources.suggested"), "accent"] : rule.source === "learned" ? [t("learning.sources.learned"), "info"] : [t("learning.sources.manual"), "neutral"];

/** "Learned from 5 rejections · 6 caught · Active since Dec 12" */
function about(rule: Rule): string {
  return [
    rule.source === "learned" && rule.evidence_count > 0 && t("learning.about.learned", { count: whole(rule.evidence_count) }),
    rule.kind === "trait" && t("learning.guidance.trait"),
    rule.hits > 0 && t(rule.meta.effect ? "learning.about.lowered" : "learning.about.caught", { count: whole(rule.hits) }),
    rule.status === "active" ? t("learning.about.active", { date: shortDay(rule.created_at) }) : rule.status === "disabled" && t("learning.about.paused"),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The decisions behind a rule. Each opens the lead it was about. */
function Evidence({ rule }: { rule: Rule }) {
  const [open, setOpen] = useState(false);
  const [drawer, openDrawer] = useLeadDrawer();
  const { data } = useQuery({ queryKey: ["learning", "evidence", rule.id], queryFn: () => api.get<RuleEvidence[]>(`/learning/rules/${rule.id}/evidence`), enabled: open });
  return (
    <Disclosure className="mt-1 text-sm" label={t("learning.evidence.show", { count: rule.evidence_count })} onToggle={setOpen}>
      <div className="py-2">
        {!data ? (
          open && <Skeleton className="h-16" />
        ) : data.length ? (
          <ul className="grid gap-1.5">
            {data.map((item) => (
              <li key={`${item.ref}-${item.created_at}`} className="flex flex-wrap items-baseline gap-x-2">
                <button type="button" className="tap font-medium text-accent hover:underline" onClick={() => openDrawer(item.ref)}>
                  {item.title}
                </button>
                <span className="text-ink-secondary">{[tCode(item.ref.startsWith("creator") ? "queue.reasons" : "entities.reasons", item.reason), item.note, ago(item.created_at)].filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-ink-secondary">{t("learning.evidence.none")}</p>
        )}
      </div>
      {drawer}
    </Disclosure>
  );
}

function RuleCard({ rule }: { rule: Rule }) {
  const change = useChange("learning");
  const undoable = useUndoable("learning");
  const canEdit = useCan("REVIEWER");
  const [editing, setEditing] = useState(false);
  const [words, setWords] = useState(rule.description);
  const filter = rule.kind === "filter";
  const sentence = formatRuleHuman(rule);
  const suggested = rule.status === "suggested";
  const [source, tone] = sourceOf(rule);
  const at = `/learning/rules/${rule.id}`;
  const patch = (body: object, after?: () => void) => change.mutate(() => api.patch(at, body).then(after));
  const ignore = () => void undoable({ run: () => api.patch(at, { status: "disabled" }), undo: () => api.patch(at, { status: "suggested" }), message: t("learning.ignored") });
  const remove = () => void undoable({ run: () => api.delete(at), undo: () => api.post(`${at}/restore`), message: t("learning.deleted") });
  return (
    <li className="border-t border-line row">
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        {!suggested && (
          <span className="mt-0.5">
            <Switch checked={rule.status === "active"} disabled={!canEdit || change.isPending} label={t(rule.status === "active" ? "learning.turnOff" : "learning.turnOn", { rule: sentence })} onChange={(on) => patch({ status: on ? "active" : "disabled" })} />
          </span>
        )}
        <div className="min-w-0 flex-1 basis-56">
          <p className="break-words">{sentence}</p>
          <p className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-ink-secondary tnum">
            <Badge tone={filter ? tone : "neutral"}>{filter ? source : t("learning.sources.instruction")}</Badge>
            {about(rule)}
          </p>
          {filter && rule.source === "learned" && rule.evidence_count > 0 && <Evidence rule={rule} />}
        </div>
        {suggested && <Needs role="REVIEWER">
          <div className="ms-auto flex gap-1.5">
            <Button size="sm" variant="primary" disabled={change.isPending} onClick={() => patch({ status: "active" }, () => toast(t("learning.applied")))}>
              {t("learning.filters.apply")}
            </Button>
            <Button size="sm" variant="ghost" disabled={change.isPending} onClick={ignore}>
              {t("learning.filters.ignore")}
            </Button>
          </div>
        </Needs>}
        {!suggested && <Needs role="REVIEWER">
          <div className="-my-1 ms-auto flex">
            <IconButton label={t("learning.editRule", { rule: sentence })} aria-expanded={editing} onClick={() => setEditing(!editing)}>
              <Pencil className="size-4" />
            </IconButton>
            <IconButton label={t("learning.deleteRule", { rule: sentence })} disabled={change.isPending} onClick={remove}>
              <Trash2 className="size-4" />
            </IconButton>
          </div>
        </Needs>}
      </div>
      {editing && filter && (
        <div className="mt-3">
          <RuleEditor type={rule.entity_type} rule={rule} busy={change.isPending} onClose={() => setEditing(false)} onSave={(draft) => patch(draft, () => setEditing(false))} />
        </div>
      )}
      {editing && !filter && (
        <form
          className="rise mt-3 grid gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            patch({ description: words }, () => setEditing(false));
          }}
        >
          <Textarea rows={2} maxLength={500} aria-label={t("learning.form.wording")} value={words} onChange={(event) => setWords(event.target.value)} />
          <span className="flex justify-end gap-2">
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
              {t("common.cancel")}
            </Button>
            <Button size="sm" type="submit" variant="primary" busy={change.isPending} disabled={!words.trim() || words === rule.description}>
              {t("common.save")}
            </Button>
          </span>
        </form>
      )}
    </li>
  );
}

/** What ScoutOS has learned and been told, as sentences that can be switched, changed and taken back. */
export function Rules({ data, type }: { data: Data; type: EntityKind }) {
  const creators = type === "creator";
  const change = useChange("learning");
  const canEdit = useCan("REVIEWER");
  const [adding, setAdding] = useState(false);
  const [text, setText] = useState("");
  const suggested = data.filters.filter((rule) => rule.status === "suggested");
  const settled = data.filters.filter((rule) => rule.status !== "suggested");
  return (
    <div className="grid gap-(--card-gap)">
      {suggested.length > 0 && (
        <Panel flush title={t("learning.filters.suggested")} hint={t("learning.filters.suggestedHint")}>
          <ul>
            {suggested.map((rule) => (
              <RuleCard key={rule.id} rule={rule} />
            ))}
          </ul>
        </Panel>
      )}
      <div className="grid items-start gap-(--card-gap) xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Panel
          flush
          title={t("learning.filters.title")}
          hint={t(creators ? "learning.filters.hint" : "learning.filters.hintAny")}
          actions={
            canEdit && (
              <Button size="sm" aria-expanded={adding} icon={<Plus className="size-4" />} onClick={() => setAdding(!adding)}>
                {t("learning.filters.add")}
              </Button>
            )
          }
        >
          {adding && (
            <div className="px-(--card-p) pb-(--card-p)">
              <RuleEditor
                type={type}
                busy={change.isPending}
                onClose={() => setAdding(false)}
                onSave={({ effect, points, ...rule }) =>
                  change.mutate(
                    async () => {
                      const added = await api.post<Rule>("/learning/rules", { entity_type: type, kind: "filter", ...rule });
                      if (effect === "penalty") await api.patch(`/learning/rules/${added.id}`, { effect, points });
                    },
                    { onSuccess: () => setAdding(false) },
                  )
                }
              />
            </div>
          )}
          {settled.length ? (
            <ul>
              {settled.map((rule) => (
                <RuleCard key={rule.id} rule={rule} />
              ))}
            </ul>
          ) : (
            !suggested.length && (
              <Empty mark="balance-rule" title={t("learning.filters.empty")} action={<LinkButton variant="primary" to={creators ? "/queue" : `/queue?type=${type}`}>{t("learning.review")}</LinkButton>}>
                {t("learning.filters.emptyHelp")}
              </Empty>
            )
          )}
          <div className="flex items-center gap-3 border-t border-line row">
            <Switch checked={data.auto_apply_filters} disabled={!canEdit || change.isPending} label={t("learning.filters.auto")} onChange={(on) => change.mutate(() => api.put("/learning/settings", { auto_apply_filters: on }))} />
            {t("learning.filters.auto")}
          </div>
        </Panel>
        <Panel flush title={t("learning.guidance.title")} hint={t("learning.guidance.hint")}>
          {data.guidance.length ? (
            <ul>
              {data.guidance.map((rule) => (
                <RuleCard key={rule.id} rule={rule} />
              ))}
            </ul>
          ) : (
            <p className="border-t border-line row text-ink-secondary">{t("learning.guidance.empty")}</p>
          )}
          <Needs role="REVIEWER">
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
          </Needs>
        </Panel>
      </div>
    </div>
  );
}
