import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { CircleAlert, Mail, MessageCircle, Pencil, RotateCcw, Send, TestTubeDiagonal } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { CopyButton } from "../../components/CopyButton";
import { MoreMenu } from "../../components/MoreMenu";
import { Badge, Button, Field, IconButton, Input, Segmented } from "../../components/ui";
import { api } from "../../lib/api";
import { copyText } from "../../lib/copy";
import { whole } from "../../lib/format";
import { t } from "../../lib/i18n";
import { holes, LONG, measure, pieces, resolved } from "../../lib/message";
import { toast, toastError } from "../../lib/toast";
import { TONES, withTone, type ToneId } from "../../lib/tone";
import type { Conversation, Message } from "../../lib/types";
import { useChange } from "../../lib/useChange";

const REPLY_STEP = 10;
/** In the order they are usually needed. Only those with something to put in are offered. */
const CHIPS = ["first_name", "creator_name", "recent_video", "hook", "product_name", "tracking_code", "sender_name"] as const;

interface Words {
  subject: string;
  body: string;
}

const dayIn = (at: Date, timeZone: string) => new Intl.DateTimeFormat("en-CA", { timeZone, dateStyle: "short" }).format(at);

/** "10:08 PM for them, so it waits until tomorrow at 10 AM" */
function when({ next_slot, creator }: Conversation): string {
  const now = new Date();
  const slot = new Date(next_slot);
  const timeZone = creator.timezone;
  const clock = new Intl.DateTimeFormat(undefined, { timeStyle: "short", timeZone }).format(now);
  if (slot.getTime() - now.getTime() < 120_000) return t("outreach.composer.awake", { time: clock });
  const hour = new Intl.DateTimeFormat(undefined, { hour: "numeric", timeZone }).format(slot);
  const days = Math.round((Date.parse(dayIn(slot, timeZone)) - Date.parse(dayIn(now, timeZone))) / 86_400_000);
  return t("outreach.composer.asleep", { time: clock, hour, day: new Intl.RelativeTimeFormat(undefined, { numeric: "auto" }).format(days, "day") });
}

/** A text with its placeholders filled in. One without a value stands out, so it is not overlooked. */
function Filled({ text, values }: { text: string; values: Record<string, string> }) {
  return pieces(text, values).map((piece, index) =>
    "text" in piece ? (
      <span key={index}>{piece.text}</span>
    ) : piece.value === null ? (
      <mark key={index} className="rounded-sm bg-warning-soft px-1 font-medium text-warning">{`{{${piece.name}}}`}</mark>
    ) : (
      <span key={index}>{piece.value}</span>
    ),
  );
}

const PILL = "press inline-flex h-7 items-center rounded-full border border-line px-2.5 text-sm text-ink-secondary hover:border-line-strong hover:text-ink disabled:opacity-50 max-md:h-11 max-md:px-3.5";

function Preview({ words, thread, cold, dm }: { words: Words; thread: Conversation; cold: boolean; dm: boolean }) {
  const { variables } = thread;
  return (
    <div data-part="preview" className="overflow-hidden rounded-md border border-line bg-canvas">
      {!dm && (
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1 border-b border-line px-4 py-3 text-sm">
          <dt className="text-ink-secondary">{t("outreach.composer.from")}</dt>
          <dd className="truncate">{variables.sender_name}</dd>
          <dt className="text-ink-secondary">{t("outreach.conversation.subject")}</dt>
          <dd className="font-medium break-words">
            <Filled text={words.subject} values={variables} />
          </dd>
        </dl>
      )}
      <div className="reading-surface px-4 py-4 [overflow-wrap:anywhere] whitespace-pre-wrap">
        <Filled text={words.body} values={variables} />
        {cold && !dm && (
          <p className="mt-4 border-t border-line pt-3 text-sm whitespace-normal text-ink-secondary">
            {thread.opt_out.trim()}
            <span className="mt-0.5 block text-xs text-ink-muted">{t("outreach.composer.footer")}</span>
          </p>
        )}
      </div>
    </div>
  );
}

/** One draft: write it, hear how long it is, try another tone, see it as it will arrive, and approve or copy it. */
export function Composer({ message, thread, title }: { message: Message; thread: Conversation; title: ReactNode }) {
  const client = useQueryClient();
  const change = useChange("outreach");
  const area = useRef<HTMLTextAreaElement>(null);
  const [saved, setSaved] = useState({ to_email: message.to_email, subject: message.subject, body: message.body });
  const [form, setForm] = useState(saved);
  const [before, setBefore] = useState<Words[]>([]);
  const [tab, setTab] = useState<"write" | "preview">("write");
  const [editingTo, setEditingTo] = useState(!message.to_email);
  const [byMail, setByMail] = useState(false);
  const [followUps, setFollowUps] = useState(true);
  const [tone, setTone] = useState<ToneId | "">("");
  const [rewriting, setRewriting] = useState(false);

  const { variables, creator, simulated, enabled, blocked, rewriter } = thread;
  const first = message.step === 0;
  const cold = message.step < REPLY_STEP;
  const dm = !form.to_email && !!creator.discord && !byMail; // ScoutOS never writes on Discord itself, so this one is for copying
  const dirty = (Object.keys(form) as (keyof typeof form)[]).some((key) => form[key] !== saved[key]);
  const body = resolved(form.body, variables);
  const subject = resolved(form.subject, variables);
  const { words, characters, seconds } = measure(body);
  const missing = holes(variables, dm ? "" : form.subject, form.body);

  // Until someone puts the caret elsewhere, a placeholder goes to the end.
  useLayoutEffect(() => {
    const node = area.current;
    node?.setSelectionRange(node.value.length, node.value.length);
  }, [tab]);
  // The field is as tall as its text.
  useLayoutEffect(() => {
    const node = area.current;
    if (!node) return;
    node.style.height = "auto";
    node.style.height = `${node.scrollHeight + 2}px`;
  }, [form.body, tab]);

  // What was typed is kept when the dialog closes, whichever way that happens.
  const unsaved = useRef<typeof form | null>(null);
  useEffect(() => {
    unsaved.current = dirty ? form : null;
  }, [dirty, form]);
  useEffect(
    () => () => {
      const words = unsaved.current;
      if (!words) return;
      // Also in the copy this page keeps, in case the same conversation is opened again before the server answers.
      client.setQueryData<Conversation>(["outreach", creator.id], (old) => old && { ...old, messages: old.messages.map((item) => (item.id === message.id ? { ...item, ...words } : item)) });
      void api.patch(`/outreach/messages/${message.id}`, words).then(() => client.invalidateQueries({ queryKey: ["outreach"] }), toastError);
    },
    [client, message.id, creator.id],
  );

  const save = async () => {
    if (!dirty) return;
    await api.patch(`/outreach/messages/${message.id}`, form);
    setSaved(form);
    unsaved.current = null;
  };
  const approve = (event: FormEvent) => {
    event.preventDefault();
    if (missing.length) return setTab("preview");
    change.mutate(() => save().then(() => api.post(`/outreach/messages/${message.id}/approve`, { follow_ups: first && followUps })), { onSuccess: () => toast(t("outreach.conversation.approved")) });
  };
  /** Use other words, and keep the ones they replace. */
  const replace = (next: Words) => {
    if (next.body === form.body && next.subject === form.subject) return toast(t("outreach.composer.same"), "info");
    setBefore([...before, { subject: form.subject, body: form.body }]);
    setForm({ ...form, ...next });
  };
  const sound = (next: ToneId) => {
    setTone(next);
    replace({ subject: form.subject, body: withTone(form.body, next, variables.hook || (variables.recent_video ? t("outreach.composer.tie", { video: variables.recent_video }) : "")) });
  };
  const rewrite = async () => {
    setRewriting(true);
    try {
      replace(await api.post<Words>("/outreach/rewrite", { creator_id: creator.id, subject: form.subject, body: form.body, tone }));
    } catch (error) {
      toastError(error);
    } finally {
      setRewriting(false);
    }
  };
  const insert = (name: string) => {
    area.current?.focus();
    // Typed in instead of set: the caret ends up behind it, and Ctrl Z takes it out again.
    document.execCommand("insertText", false, `{{${name}}}`);
  };
  const whole_ = dm || !subject ? body : `${subject}\n\n${body}`;

  return (
    <form onSubmit={approve} data-part="composer" className="grid gap-3.5 rounded-lg border border-line-strong bg-surface p-3.5">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2">
        <span className="flex flex-wrap items-center gap-2 text-sm font-medium">
          {title}
          {simulated && (
            <Badge tone="warning" icon={<TestTubeDiagonal className="size-3" aria-hidden />}>
              {t("outreach.composer.dryRun")}
            </Badge>
          )}
        </span>
        <Segmented className="ms-auto" label={t("outreach.composer.view")} value={tab} onChange={setTab} items={(["write", "preview"] as const).map((id) => ({ id, label: t(`outreach.composer.${id}`) }))} />
      </div>
      {message.error && <p className="text-sm text-danger">{message.error}</p>}

      <div className="grid gap-1">
        {dm ? (
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-line bg-sunken px-3 py-1">
              <MessageCircle className="size-3.5 shrink-0 text-ink-secondary" aria-hidden /> <span className="truncate">{creator.discord}</span>
            </span>
            <button type="button" className="tap text-accent hover:underline" onClick={() => { setByMail(true); setEditingTo(true); }}>
              {t("outreach.composer.useEmail")}
            </button>
            <span className="basis-full text-ink-secondary">{t("outreach.composer.dm")}</span>
          </p>
        ) : editingTo || !form.to_email ? (
          <Field label={t("outreach.conversation.to")}>
            {(id) => <Input id={id} type="email" required value={form.to_email} onChange={(event) => setForm({ ...form, to_email: event.target.value })} onBlur={(event) => event.target.validity.valid && setEditingTo(false)} className="max-w-sm" />}
          </Field>
        ) : (
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
            <span className="text-ink-secondary">{t("outreach.conversation.to")}</span>
            <span className="inline-flex max-w-full min-w-0 items-center gap-1.5 rounded-full border border-line bg-sunken py-0.5 ps-3 pe-0.5">
              <Mail className="size-3.5 shrink-0 text-ink-secondary" aria-hidden /> <span className="truncate">{form.to_email}</span>
              <IconButton small label={t("outreach.composer.changeTo")} onClick={() => setEditingTo(true)}>
                <Pencil className="size-3.5" />
              </IconButton>
            </span>
            {cold && <span className="text-ink-secondary">{when(thread)}</span>}
          </p>
        )}
      </div>

      {tab === "preview" ? (
        <Preview words={form} thread={thread} cold={cold} dm={dm} />
      ) : (
        <>
          {!dm && <Field label={t("outreach.conversation.subject")}>{(id) => <Input id={id} required maxLength={300} value={form.subject} onChange={(event) => setForm({ ...form, subject: event.target.value })} />}</Field>}
          <div className="grid gap-2">
            <Field label={t("outreach.conversation.message")}>{(id) => <textarea id={id} ref={area} required rows={6} maxLength={10_000} value={form.body} onChange={(event) => setForm({ ...form, body: event.target.value })} className="control reading-surface max-w-none resize-none overflow-hidden" />}</Field>
            <div role="group" aria-label={t("outreach.composer.insert")} className="flex flex-wrap items-center gap-1.5">
              <span className="text-sm text-ink-secondary">{t("outreach.composer.insert")}</span>
              {CHIPS.filter((name) => variables[name]).map((name) => (
                <button key={name} type="button" title={variables[name]} className={PILL} onClick={() => insert(name)}>
                  {t(`outreach.composer.chips.${name}`)}
                </button>
              ))}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <span id="tone-label" className="text-sm text-ink-secondary">
              {t("outreach.composer.tone")}
            </span>
            <span role="group" aria-labelledby="tone-label" className="flex flex-wrap gap-1.5">
              {TONES.map((id) => (
                <button key={id} type="button" className={clsx(PILL, tone === id && "border-line-strong text-ink")} disabled={!form.body.trim()} onClick={() => sound(id)}>
                  {t(`outreach.composer.tones.${id}`)}
                </button>
              ))}
            </span>
            {rewriter && (
              <Button size="sm" variant="ghost" busy={rewriting} disabled={!form.body.trim()} onClick={() => void rewrite()}>
                {t("outreach.composer.rewrite", { name: rewriter })}
              </Button>
            )}
            {before.length > 0 && (
              <Button
                size="sm"
                variant="ghost"
                icon={<RotateCcw className="size-3.5" />}
                onClick={() => {
                  setForm({ ...form, ...before.at(-1)! });
                  setBefore(before.slice(0, -1));
                }}
              >
                {t("outreach.composer.revert")}
              </Button>
            )}
          </div>
        </>
      )}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-secondary">
        <span data-part="counts" className="tnum">
          {t("outreach.composer.counts", { words: whole(words), characters: whole(characters) })} · {seconds < 90 ? t("outreach.composer.seconds", { count: seconds }) : t("outreach.composer.minutes", { count: (seconds / 60).toFixed(1) })}
        </span>
        {first && words > LONG && <span className="text-ink-muted">{t("outreach.composer.long")}</span>}
      </div>
      {missing.length > 0 && (
        <p role="status" className="flex items-start gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">
          <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /> {t("outreach.composer.missing", { names: missing.map((name) => `{{${name}}}`).join(", ") })}
        </p>
      )}
      {first && !dm && (
        <label className="flex min-h-6 items-center gap-2 text-sm max-md:min-h-11">
          <input type="checkbox" className="size-4" checked={followUps} onChange={(event) => setFollowUps(event.target.checked)} />
          {t("outreach.conversation.followUps", { days: thread.follow_up_days.join(" & ") })}
        </label>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex items-center">
          <CopyButton text={whole_} label={t("outreach.composer.copy")} />
          {!dm && <MoreMenu label={t("outreach.composer.copyMore")} items={[{ id: "body", label: t("outreach.composer.copyBody"), run: () => void copyText(body) }]} />}
        </span>
        <span className="ms-auto flex flex-wrap justify-end gap-2">
          <Button
            variant="ghost"
            onClick={() => {
              unsaved.current = null;
              change.mutate(() => api.delete(`/outreach/messages/${message.id}`));
            }}
          >
            {t("common.delete")}
          </Button>
          {dirty && (
            <Button busy={change.isPending} onClick={() => change.mutate(save)}>
              {t("common.save")}
            </Button>
          )}
          {!dm && (
            <Button type="submit" variant="primary" icon={<Send className="size-4" />} disabled={!enabled || blocked || missing.length > 0} busy={change.isPending}>
              {t(simulated ? "outreach.conversation.approveDry" : "outreach.conversation.approve")}
            </Button>
          )}
        </span>
      </div>
      {!enabled && !dm && <p className="text-end text-sm text-ink-secondary">{t("outreach.off")}</p>}
    </form>
  );
}
