import clsx from "clsx";
import { Check, ChevronDown, ListFilter, X } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { NO_FILTERS, pillsOf, SCORE_STEPS, UNTAGGED, withPick, type Facet, type LeadFilters, type Pill } from "../lib/filters";
import { whole } from "../lib/format";
import { usePhone } from "../hooks/useMedia";
import { t } from "../lib/i18n";
import { toast } from "../lib/toast";
import type { LeadTag } from "../lib/types";
import { Modal } from "./Dialog";
import { Popover } from "./Popover";
import { Button, Input } from "./ui";

type Option = Facet["options"][number];

interface Props {
  value: LeadFilters;
  onChange: (next: LeadFilters) => void;
  facets?: Facet[];
  tags?: LeadTag[];
  /** How many results the filters leave. */
  total?: number;
  /** What stands in the same row on a phone, such as the search field. */
  before?: ReactNode;
  /** What can be done with the whole choice, at the end of the row. */
  after?: ReactNode;
  sort?: { value: string; options: Option[]; onChange: (value: string) => void };
  /** One button for everything, where there is no room for a row of chips. */
  compact?: boolean;
  className?: string;
}

interface Group {
  id: string;
  label: string;
  on: boolean;
  editor: (close?: () => void) => ReactNode;
}

const ROW = "flex min-h-9 w-full items-center gap-2.5 rounded-sm px-2 text-start text-base hover:bg-sunken max-md:min-h-11";

function Choices({ options, value, onPick, any = true, label }: { options: Option[]; value: string; onPick: (value: string) => void; any?: boolean; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="scroll-slim grid max-h-72 overflow-y-auto">
      {[...(any ? [{ value: "", label: t("queue.filters.any"), count: undefined }] : []), ...options].map((option) => (
        <button key={option.value} type="button" role="radio" aria-checked={option.value === value} data-first={option.value === value || undefined} onClick={() => onPick(option.value)} className={ROW}>
          <Check className={clsx("size-4 shrink-0 text-accent", option.value !== value && "invisible")} aria-hidden />
          <span className="min-w-0 flex-1 truncate">{option.label}</span>
          {option.count !== undefined && <span className="tnum text-xs text-ink-muted">{whole(option.count)}</span>}
        </button>
      ))}
    </div>
  );
}

function Checks({ options, values, onChange, label }: { options: Option[]; values: string[]; onChange: (values: string[]) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="scroll-slim grid max-h-72 overflow-y-auto">
      {options.map((option) => (
        <label key={option.value} className={clsx(ROW, "cursor-pointer")}>
          <input type="checkbox" className="size-4 accent-(--accent)" checked={values.includes(option.value)} onChange={(event) => onChange(event.target.checked ? [...values, option.value] : values.filter((other) => other !== option.value))} />
          <span className="min-w-0 flex-1 truncate">{option.label}</span>
          {option.count !== undefined && <span className="tnum text-xs text-ink-muted">{whole(option.count)}</span>}
        </label>
      ))}
    </div>
  );
}

/** A slider, a number field and the usual steps, always showing the same value. */
function ScoreEditor({ value, onChange }: { value: number; onChange: (score: number) => void }) {
  const id = useId();
  const set = (next: number) => onChange(Math.min(100, Math.max(0, Math.round(next) || 0)));
  return (
    <div className="grid gap-3 p-1.5">
      <div className="flex items-center gap-3">
        <input id={id} type="range" min={0} max={100} value={value} aria-label={t("queue.filters.score")} onChange={(event) => set(Number(event.target.value))} className="h-6 min-w-0 flex-1 accent-(--accent) max-md:h-11" />
        <Input type="number" inputMode="numeric" min={0} max={100} value={value || ""} placeholder="0" aria-label={t("queue.filters.score")} onChange={(event) => set(Number(event.target.value))} className="w-18 text-end tnum" />
      </div>
      <div className="grid grid-cols-4 gap-1.5">
        {SCORE_STEPS.map((step) => (
          <button key={step} type="button" aria-pressed={value === step} onClick={() => set(step)} className={clsx("press h-8 rounded-md border text-sm max-md:h-11", value === step ? "border-accent bg-accent-soft font-medium text-accent" : "border-line hover:border-line-strong")}>
            {step ? t("queue.filters.scoreFrom", { score: step }) : t("queue.filters.any")}
          </button>
        ))}
      </div>
    </div>
  );
}

const PILL = "inline-flex h-8 items-center rounded-full border text-sm whitespace-nowrap max-md:h-11";

/** A filter that is on. Its name is also its remove button, so a phone needs no second target. */
const PillButton = ({ pill, onRemove }: { pill: Pill; onRemove: () => void }) => (
  <button type="button" aria-label={t("queue.filters.remove", { name: pill.text })} onClick={onRemove} className={clsx(PILL, "press max-w-full gap-1.5 border-accent/40 bg-accent-soft ps-3 pe-2 font-medium text-accent hover:border-accent")}>
    <span className="truncate">{pill.text}</span>
    <X className="size-3.5 shrink-0" aria-hidden />
  </button>
);

export function FilterChipsBar({ value, onChange, facets = [], tags = [], total, before, after, sort, compact, className }: Props) {
  const phone = usePhone() || !!compact;
  const [sheet, setSheet] = useState(false);
  const pills = pillsOf(value, facets, tags);
  const pick = (key: string, values: string[]) => {
    onChange({ ...value, picks: withPick(value.picks, key, values) });
  };
  const single = (run: (next: string) => void, close?: () => void) => (next: string) => {
    run(next);
    close?.();
  };
  const contacts = (["email", "chat", "missing"] as const).map((id) => ({ value: id as string, label: t(`queue.filters.contacts.${id}`) }));
  const notes = (["any", "pinned"] as const).map((id) => ({ value: id as string, label: t(`queue.filters.noteChoices.${id}`) }));
  const tagged = [...tags.map((tag) => ({ value: tag.slug, label: tag.name })), { value: UNTAGGED, label: t("queue.filters.untagged") }];

  const groups: Group[] = [
    { id: "score", label: t("queue.filters.score"), on: value.score > 0, editor: () => <ScoreEditor value={value.score} onChange={(score) => onChange({ ...value, score })} /> },
    ...facets.map(
      (facet): Group => ({
        id: facet.key,
        label: facet.label,
        on: !!value.picks[facet.key]?.length,
        editor: (close) =>
          facet.multi ? (
            <Checks label={facet.label} options={facet.options} values={value.picks[facet.key] ?? []} onChange={(next) => pick(facet.key, next)} />
          ) : (
            <Choices label={facet.label} options={facet.options} value={value.picks[facet.key]?.[0] ?? ""} onPick={single((next) => pick(facet.key, next ? [next] : []), close)} />
          ),
      }),
    ),
    { id: "contact", label: t("queue.filters.contact"), on: !!value.contact, editor: (close) => <Choices label={t("queue.filters.contact")} options={contacts} value={value.contact} onPick={single((next) => onChange({ ...value, contact: next as LeadFilters["contact"] }), close)} /> },
    ...(tags.length ? [{ id: "tags", label: t("queue.filters.tags"), on: value.tags.length > 0, editor: () => <Checks label={t("queue.filters.tags")} options={tagged} values={value.tags} onChange={(next) => onChange({ ...value, tags: next })} /> }] : []),
    { id: "notes", label: t("queue.filters.notes"), on: !!value.notes, editor: (close) => <Choices label={t("queue.filters.notes")} options={notes} value={value.notes} onPick={single((next) => onChange({ ...value, notes: next as LeadFilters["notes"] }), close)} /> },
  ];

  const clear = () => {
    const before = value;
    onChange(NO_FILTERS);
    toast(t("queue.filters.cleared"), "info", { label: t("common.undo"), run: () => onChange(before) });
  };
  const clearButton = pills.length > 0 && (
    <Button variant="ghost" size="sm" onClick={clear}>
      {t("queue.filters.clear")}
    </Button>
  );

  return (
    <div role="group" aria-label={t("queue.filters.label")} className={clsx("flex flex-wrap items-center gap-1.5", className)}>
      {phone && before}
      {phone ? (
        <Button size={compact ? "sm" : "md"} variant={compact ? "ghost" : "secondary"} icon={<ListFilter className="size-4" />} aria-haspopup="dialog" onClick={() => setSheet(true)}>
          {pills.length ? t("queue.filters.count", { count: pills.length }) : t("queue.filters.label")}
        </Button>
      ) : (
        groups.map((group) => (
          <Popover
            key={group.id}
            label={group.label}
            buttonClass={clsx(PILL, "press gap-1 ps-3 pe-2", group.on ? "border-line-strong bg-surface font-medium text-ink" : "border-line bg-surface text-ink-secondary hover:border-line-strong hover:text-ink")}
            button={
              <>
                {group.label}
                <ChevronDown className="size-3.5 text-ink-muted" aria-hidden />
              </>
            }
          >
            {group.editor}
          </Popover>
        ))
      )}
      {pills.length > 0 && !phone && <span aria-hidden className="mx-1 h-5 w-px bg-line" />}
      {!compact && pills.length > 0 && (
        <div className={clsx("flex flex-wrap items-center gap-1.5", phone && "basis-full")}>
          {pills.map((pill) => (
            <PillButton key={pill.id} pill={pill} onRemove={() => onChange(pill.without)} />
          ))}
          {clearButton}
        </div>
      )}
      {after}
      {sheet && phone && (
        <Modal
          open
          onClose={() => setSheet(false)}
          title={t("queue.filters.label")}
          footer={
            <>
              {clearButton}
              <Button variant="primary" className="flex-1" onClick={() => setSheet(false)}>
                {t("queue.filters.show", { count: whole(total ?? 0) })}
              </Button>
            </>
          }
        >
          <div className="grid gap-5">
            {sort && (
              <section>
                <h3 className="mb-1.5 text-sm font-semibold">{t("queue.sort.label")}</h3>
                <Choices any={false} label={t("queue.sort.label")} options={sort.options} value={sort.value} onPick={sort.onChange} />
              </section>
            )}
            {groups.map((group) => (
              <section key={group.id}>
                <h3 className="mb-1.5 text-sm font-semibold">{group.label}</h3>
                {group.editor()}
              </section>
            ))}
          </div>
        </Modal>
      )}
    </div>
  );
}
