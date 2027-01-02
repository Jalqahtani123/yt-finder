import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import { LoadError } from "../../components/Empty";
import { Badge, Button, Field, Input, PageSkeleton, Panel, Switch, Textarea } from "../../components/ui";
import { DryRunNote } from "../../components/DryRunNote";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import { toast } from "../../lib/toast";
import type { SettingsData } from "../../lib/types";
import { splitList, useChange } from "../../lib/useChange";

function WithSettings({ children }: { children: (data: SettingsData) => ReactNode }) {
  const { data, error, refetch } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<SettingsData>("/settings") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  return data ? children(data) : <PageSkeleton />;
}

const NUMBERS = ["min_subscribers", "max_subscribers", "min_avg_views"] as const;
const LISTS = ["target_languages", "target_regions", "exclude_keywords"] as const;

function ProfileForm({ data }: { data: SettingsData }) {
  const canEdit = useCan("ADMIN");
  const change = useChange("settings", "workspaces");
  const { profile } = data;
  const [form, setForm] = useState<Record<string, string>>(() =>
    Object.fromEntries(Object.entries(profile).map(([key, value]) => [key, Array.isArray(value) ? value.join(", ") : String(value)])),
  );
  const bind = (key: keyof SettingsData["profile"]) => ({ value: form[key], onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }) });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body: Record<string, unknown> = { ...form };
    for (const key of NUMBERS) body[key] = Number(form[key]);
    for (const key of LISTS) body[key] = splitList(form[key]);
    body.target_languages = splitList(form.target_languages.toLowerCase());
    body.target_regions = splitList(form.target_regions.toUpperCase());
    change.mutate(() => api.patch("/settings", { profile: body }), { onSuccess: () => toast(t("common.saved")) });
  };
  const field = (key: keyof SettingsData["profile"], input: (id: string) => ReactNode, help?: string) => (
    <Field label={t(`settings.profile.${key}`)} help={help}>
      {input}
    </Field>
  );
  return (
    <form onSubmit={submit}>
      <fieldset disabled={!canEdit} className="grid gap-(--card-gap)">
        <Panel title={t("settings.profile.offer")} hint={t("settings.profile.offerHint")}>
          <div className="grid gap-(--card-gap) sm:grid-cols-2">
            {field("name", (id) => <Input id={id} required maxLength={120} {...bind("name")} />)}
            {field("product_name", (id) => <Input id={id} maxLength={160} {...bind("product_name")} />)}
            {field("product_url", (id) => <Input id={id} type="url" placeholder="https://" {...bind("product_url")} />)}
            {field("sender_name", (id) => <Input id={id} maxLength={120} {...bind("sender_name")} />)}
            <div className="sm:col-span-2">{field("product_pitch", (id) => <Textarea id={id} rows={3} maxLength={2000} {...bind("product_pitch")} />)}</div>
          </div>
        </Panel>
        <Panel title={t("settings.profile.audience")} hint={t("settings.profile.audienceHint")}>
          <div className="grid gap-(--card-gap) sm:grid-cols-2">
            <div className="sm:col-span-2">{field("niche_description", (id) => <Textarea id={id} rows={2} maxLength={2000} {...bind("niche_description")} />)}</div>
            {field("target_languages", (id) => <Input id={id} placeholder="en, es" {...bind("target_languages")} />, t("settings.profile.codes"))}
            {field("target_regions", (id) => <Input id={id} placeholder="US, GB" {...bind("target_regions")} />, t("settings.profile.codes"))}
            {field("min_subscribers", (id) => <Input id={id} type="number" min={0} required {...bind("min_subscribers")} />)}
            {field("max_subscribers", (id) => <Input id={id} type="number" min={1} required {...bind("max_subscribers")} />)}
            {field("min_avg_views", (id) => <Input id={id} type="number" min={0} required {...bind("min_avg_views")} />)}
            {field("currency", (id) => <Input id={id} pattern="[A-Z]{3}" maxLength={3} required {...bind("currency")} />)}
            <div className="sm:col-span-2">{field("exclude_keywords", (id) => <Textarea id={id} rows={2} {...bind("exclude_keywords")} />, t("common.commaHelp"))}</div>
          </div>
        </Panel>
      </fieldset>
      <div className="mt-(--card-gap)">
        <Needs role="ADMIN">
          <Button type="submit" variant="primary" busy={change.isPending}>
            {t("common.save")}
          </Button>
        </Needs>
      </div>
    </form>
  );
}

export const WorkspaceProfile = () => <WithSettings>{(data) => <ProfileForm data={data} />}</WithSettings>;

function Toggle({ title, help, checked, onChange, disabled, note }: { title: string; help: ReactNode; checked: boolean; onChange: (on: boolean) => void; disabled?: boolean; note?: ReactNode }) {
  return (
    <li className="flex items-start gap-(--card-gap) border-t border-line row first:border-0">
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2 font-medium">
          {title} {note}
        </p>
        <p className="mt-0.5 text-sm text-ink-secondary">{help}</p>
      </div>
      <Switch checked={checked} onChange={onChange} label={title} disabled={disabled} />
    </li>
  );
}

function Threshold({ label, help, value, save, disabled }: { label: string; help: string; value: number; save: (value: number) => void; disabled: boolean }) {
  const [draft, setDraft] = useState(value);
  return (
    <div className="grid gap-2 row">
      <div className="flex items-baseline justify-between gap-(--card-gap)">
        <span className="font-medium">{label}</span>
        <span className="tnum">{draft}</span>
      </div>
      <input
        type="range"
        min={0}
        max={100}
        value={draft}
        disabled={disabled}
        aria-label={label}
        onChange={(e) => setDraft(Number(e.target.value))}
        onPointerUp={() => draft !== value && save(draft)}
        onKeyUp={() => draft !== value && save(draft)}
        className="accent-(--accent)"
      />
      <p className="text-sm text-ink-secondary">{help}</p>
    </div>
  );
}

export function Features() {
  const canEdit = useCan("ADMIN");
  const change = useChange("settings");
  const patch = (body: object) => change.mutate(() => api.patch("/settings", body));
  return (
    <WithSettings>
      {(data) => (
        <>
          <DryRunNote />
          <Panel title={t("settings.features.title")} flush>
            <ul className="border-t border-line">
              <Toggle
                title={t("settings.features.vision")}
                help={t("settings.features.visionHelp")}
                checked={data.vision_scoring_enabled}
                disabled={!canEdit}
                onChange={(on) => patch({ vision_scoring_enabled: on })}
              />
              <Toggle
                title={t("settings.features.outreach")}
                help={t("settings.features.outreachHelp")}
                note={data.environment.dry_run && <Badge tone="warning">{t("common.dryRun")}</Badge>}
                checked={data.outreach_enabled}
                disabled={!canEdit}
                onChange={(on) => patch({ outreach_enabled: on })}
              />
            </ul>
          </Panel>
          <Panel title={t("settings.platforms.title")} hint={t("settings.platforms.hint")} flush>
            <ul className="border-t border-line">
              {data.connectors.map((item) => (
                <Toggle
                  key={item.id}
                  title={item.name}
                  help={
                    item.connected ? (
                      item.last_run_at ? t("settings.platforms.lastRun", { when: ago(item.last_run_at) }) : t("settings.platforms.ready")
                    ) : (
                      <Link className="link" to={`/integrations?open=${item.id}`}>
                        {t("settings.platforms.connect", { name: item.name })}
                      </Link>
                    )
                  }
                  checked={item.enabled && item.connected}
                  disabled={!canEdit || !item.connected}
                  onChange={(on) => patch({ connectors: { [item.id]: on } })}
                />
              ))}
            </ul>
          </Panel>
          <Panel flush>
            <Threshold label={t("settings.features.minScore")} help={t("settings.features.minScoreHelp")} value={data.min_queue_score} disabled={!canEdit} save={(value) => patch({ min_queue_score: value })} />
          </Panel>
        </>
      )}
    </WithSettings>
  );
}

const ALERTS = ["creators", "replies", "promo", "quota", "digest"] as const;

export function Alerts() {
  const canEdit = useCan("ADMIN");
  const change = useChange("settings");
  const patch = (alerts: object) => change.mutate(() => api.patch("/settings", { alerts }));
  return (
    <WithSettings>
      {(data) => (
        <Panel title={t("settings.alerts.title")} hint={<>{t("settings.alerts.hint")} <Link className="link" to="/integrations">{t("common.nav.integrations")}</Link></>} flush>
          <ul className="border-t border-line">
            {ALERTS.map((kind) => (
              <Toggle key={kind} title={t(`settings.alerts.${kind}`)} help={t(`settings.alerts.${kind}Help`)} checked={data.alerts[kind]} disabled={!canEdit} onChange={(on) => patch({ [kind]: on })} />
            ))}
          </ul>
          <div className="border-t border-line">
            <Threshold label={t("settings.alerts.threshold")} help={t("settings.alerts.thresholdHelp")} value={data.alerts.threshold} disabled={!canEdit} save={(threshold) => patch({ threshold })} />
          </div>
        </Panel>
      )}
    </WithSettings>
  );
}
