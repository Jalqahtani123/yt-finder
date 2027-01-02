import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronLeft, ChevronRight, MoonStar, Pencil, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { Button, Field, IconButton, Input, PageSkeleton, Panel } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { fromLocalInput, toLocalInput } from "../../lib/copy";
import { clock, dateTime } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import type { Promo, Wave } from "../../lib/types";
import { useChange } from "../../lib/useChange";

const dayKey = (value: Date | string) => new Date(value).toDateString();
const DAY = 86_400_000;

/** Weeks for one month, starting on the locale's first weekday where the browser knows it. */
function monthDays(month: Date): Date[] {
  const locale = new Intl.Locale(navigator.language) as Intl.Locale & { weekInfo?: { firstDay: number }; getWeekInfo?: () => { firstDay: number } };
  const firstDay = (locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay ?? 1;
  const lead = (month.getDay() - (firstDay % 7) + 7) % 7;
  const total = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
  return Array.from({ length: Math.ceil((lead + total) / 7) * 7 }, (_, i) => new Date(month.getFullYear(), month.getMonth(), 1 - lead + i));
}

function theirHour(iso: string, timeZone: string) {
  return Number(new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone }).format(new Date(iso)));
}

function WaveForm({ wave, promos, onClose }: { wave?: Wave; promos: Promo[]; onClose: () => void }) {
  const change = useChange("promos");
  const [openedAt] = useState(() => new Date(Math.ceil((Date.now() + 7 * DAY) / 3_600_000) * 3_600_000).toISOString());
  const [form, setForm] = useState({ name: wave?.name ?? "", drop_at: toLocalInput(wave?.drop_at ?? openedAt), stagger: String(wave?.stagger_minutes ?? 30) });
  const [chosen, setChosen] = useState<number[]>(wave?.slots.map((slot) => slot.promo_id) ?? []);
  const options = promos.filter((promo) => promo.status === "booked" || chosen.includes(promo.id));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = { name: form.name, drop_at: fromLocalInput(form.drop_at), stagger_minutes: Number(form.stagger), notes: wave?.notes ?? "", promo_ids: chosen };
    change.mutate(() => (wave ? api.put(`/waves/${wave.id}`, body) : api.post("/waves", body)), { onSuccess: onClose });
  };
  return (
    <Modal open wide onClose={onClose} title={t(wave ? "outreach.calendar.edit" : "outreach.calendar.new")} footer={<Button type="submit" form="wave" variant="primary" busy={change.isPending}>{t("outreach.calendar.save")}</Button>}>
      <form id="wave" onSubmit={submit} className="grid gap-(--card-gap) sm:grid-cols-2">
        <div className="sm:col-span-2">
          <Field label={t("outreach.calendar.name")}>{(id) => <Input id={id} required maxLength={120} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />}</Field>
        </div>
        <Field label={t("outreach.calendar.dropAt")}>{(id) => <Input id={id} type="datetime-local" required value={form.drop_at} onChange={(e) => setForm({ ...form, drop_at: e.target.value })} />}</Field>
        <Field label={t("outreach.calendar.stagger")}>{(id) => <Input id={id} type="number" min={0} max={1440} required value={form.stagger} onChange={(e) => setForm({ ...form, stagger: e.target.value })} />}</Field>
        <fieldset className="grid gap-1.5 sm:col-span-2">
          <legend className="mb-1.5 text-sm font-medium">{t("outreach.calendar.members")}</legend>
          {options.map((promo) => (
            <label key={promo.id} className="flex items-center gap-2.5 rounded-md border border-line px-3 py-2 text-sm">
              <input type="checkbox" className="accent-(--accent)" checked={chosen.includes(promo.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, promo.id] : chosen.filter((id) => id !== promo.id))} />
              <span className="flex-1">{promo.title}</span>
              {form.drop_at && chosen.includes(promo.id) && (
                <span className="text-ink-secondary">
                  {dateTime(new Date(new Date(form.drop_at).getTime() + chosen.indexOf(promo.id) * Number(form.stagger) * 60_000).toISOString(), promo.timezone)} {t("outreach.calendar.local")}
                </span>
              )}
            </label>
          ))}
          {!options.length && <p className="text-sm text-ink-secondary">{t("outreach.calendar.noMembers")}</p>}
        </fieldset>
      </form>
    </Modal>
  );
}

export function Calendar() {
  const canEdit = useCan("REVIEWER");
  const change = useChange("promos");
  const [today] = useState(() => new Date());
  const [month, setMonth] = useState(() => new Date(today.getFullYear(), today.getMonth(), 1));
  const [editing, setEditing] = useState<Wave | "new" | null>(null);
  const promoQuery = useQuery({ queryKey: ["promos"], queryFn: () => api.get<{ items: Promo[] }>("/promos") });
  const waveQuery = useQuery({ queryKey: ["promos", "waves"], queryFn: () => api.get<Wave[]>("/waves") });
  const error = promoQuery.error ?? waveQuery.error;
  if (error) return <LoadError error={error} retry={() => void Promise.all([promoQuery.refetch(), waveQuery.refetch()])} />;
  if (!promoQuery.data || !waveQuery.data) return <PageSkeleton />;
  const waves = waveQuery.data;
  const promos = promoQuery.data.items.filter((promo) => promo.status !== "cancelled");
  const days = monthDays(month);
  const shift = (by: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + by, 1));
  return (
    <div className="grid items-start gap-(--card-gap) lg:grid-cols-[minmax(0,1fr)_22rem]">
      <Panel
        flush
        title={new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" }).format(month)}
        actions={
          <span className="-my-1.5 flex items-center">
            <Button size="sm" variant="ghost" onClick={() => setMonth(new Date(today.getFullYear(), today.getMonth(), 1))}>{t("outreach.calendar.today")}</Button>
            <IconButton label={t("outreach.calendar.previous")} onClick={() => shift(-1)}><ChevronLeft className="size-4" /></IconButton>
            <IconButton label={t("outreach.calendar.nextMonth")} onClick={() => shift(1)}><ChevronRight className="size-4" /></IconButton>
          </span>
        }
      >
        <div className="grid grid-cols-7 border-t border-line text-xs">
          {days.slice(0, 7).map((day) => (
            <span key={day.getDay()} className="px-2 py-1.5 font-medium text-ink-secondary">
              {new Intl.DateTimeFormat(undefined, { weekday: "short" }).format(day)}
            </span>
          ))}
          {days.map((day) => {
            const drops = promos.filter((promo) => promo.drop_at && dayKey(promo.drop_at) === dayKey(day)).toSorted((a, b) => (a.drop_at ?? "").localeCompare(b.drop_at ?? ""));
            const here = waves.filter((wave) => dayKey(wave.drop_at) === dayKey(day));
            return (
              <div key={day.toISOString()} className={clsx("min-h-16 min-w-0 border-t border-line p-1 not-nth-[7n+1]:border-s sm:min-h-24 sm:p-1.5", day.getMonth() !== month.getMonth() && "bg-sunken/50")}>
                <span className={clsx("inline-flex size-5 items-center justify-center rounded-full tnum", dayKey(day) === dayKey(today) ? "bg-accent font-medium text-canvas" : day.getMonth() === month.getMonth() ? "text-ink-secondary" : "text-ink-muted")}>{day.getDate()}</span>
                {here.map((wave) => (
                  <button key={wave.id} type="button" disabled={!canEdit} onClick={() => setEditing(wave)} title={wave.name} className="hit mt-1 block w-full truncate rounded bg-accent-soft px-1 py-0.5 text-start font-medium text-accent">
                    {wave.name}
                  </button>
                ))}
                {drops.slice(0, 3).map((promo) => (
                  <span key={promo.id} title={`${promo.title}, ${dateTime(promo.drop_at ?? "")}`} className="mt-1 block truncate rounded border border-line px-1 py-0.5 text-ink-secondary">
                    {promo.title}
                    <span className="block text-ink-muted max-sm:hidden">{clock(promo.drop_at ?? "")}</span>
                  </span>
                ))}
                {drops.length > 3 && <span className="mt-0.5 block px-1 text-ink-muted">{t("outreach.calendar.more", { count: drops.length - 3 })}</span>}
              </div>
            );
          })}
        </div>
      </Panel>
      <Panel flush title={t("outreach.calendar.waves")} hint={t("outreach.calendar.wavesHint")} actions={<Needs role="REVIEWER"><Button size="sm" icon={<Plus className="size-4" />} onClick={() => setEditing("new")}>{t("outreach.calendar.new")}</Button></Needs>}>
        {waves.map((wave) => (
          <section key={wave.id} className="border-t border-line row">
            <div className="flex items-start gap-2">
              <div className="min-w-0 flex-1">
                <h3 className="text-base font-medium">{wave.name}</h3>
                <p className="text-ink-secondary">
                  {dateTime(wave.drop_at)} {t("outreach.calendar.yours")}
                </p>
              </div>
              <Needs role="REVIEWER">
                <span className="-me-2 flex">
                  <IconButton label={`${t("common.edit")} ${wave.name}`} onClick={() => setEditing(wave)}><Pencil className="size-4" /></IconButton>
                  <IconButton label={`${t("common.delete")} ${wave.name}`} onClick={() => change.mutate(() => api.delete(`/waves/${wave.id}`))}><Trash2 className="size-4" /></IconButton>
                </span>
              </Needs>
            </div>
            <ul className="mt-2 grid gap-1.5">
              {wave.slots.map((slot) => {
                const hour = slot.drop_at ? theirHour(slot.drop_at, slot.timezone) : 12;
                return (
                  <li key={slot.promo_id} className="flex items-center justify-between gap-3">
                    <span className="truncate">{slot.title}</span>
                    <span className="flex shrink-0 items-center gap-1 text-ink-secondary">
                      {(hour < 9 || hour >= 23) && <span title={t("outreach.calendar.outside")}><MoonStar className="size-3.5 text-warning" aria-label={t("outreach.calendar.outside")} /></span>}
                      {slot.drop_at && new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit", timeZone: slot.timezone, timeZoneName: "short" }).format(new Date(slot.drop_at))}
                    </span>
                  </li>
                );
              })}
            </ul>
            {wave.connected.length > 0 && (
              <p className="mt-2.5 text-ink-secondary" title={t("outreach.calendar.connectedHelp")}>
                {t("outreach.calendar.connected")}: {wave.connected.map((item) => item.title).join(", ")}
              </p>
            )}
          </section>
        ))}
        {!waves.length && <Empty mark="clock-arc" title={t("outreach.calendar.empty")} action={<Needs role="REVIEWER"><Button onClick={() => setEditing("new")}>{t("outreach.calendar.new")}</Button></Needs>}>{t("outreach.calendar.emptyHelp")}</Empty>}
      </Panel>
      {editing && <WaveForm wave={editing === "new" ? undefined : editing} promos={promos} onClose={() => setEditing(null)} />}
    </div>
  );
}
