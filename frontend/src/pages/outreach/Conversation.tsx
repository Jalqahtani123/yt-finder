import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { CalendarCheck, ExternalLink, PanelRightOpen, PenLine, Reply, Send, Undo2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { useLeadDrawer } from "../../components/LeadDrawer";
import { LinkStatus } from "../../components/LinkStatus";
import { Badge, Button, Field, Input, PageSkeleton, Select, Textarea } from "../../components/ui";
import { api } from "../../lib/api";
import { ago, dateTime, money } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import { toast } from "../../lib/toast";
import type { Conversation, Message, PitchTemplate, Promo, PromoResult, Stage } from "../../lib/types";
import { useChange } from "../../lib/useChange";
import { Negotiation } from "./Negotiation";
import { REPLY_TONE } from "./tones";

const STATUS_TONE = { draft: "accent", queued: "warning", sending: "warning", sent: "positive", simulated: "positive", failed: "danger", cancelled: "neutral", received: "neutral" } as const;
const REPLY_STEP = 10;

function stepLabel(message: Message, name: string) {
  if (message.direction === "in") return t("outreach.conversation.from", { name });
  if (message.step === 0) return t("outreach.conversation.first");
  return message.step >= REPLY_STEP ? t("outreach.conversation.answer") : t("outreach.conversation.followUp", { n: message.step });
}

function Draft({ message, data, simulated, enabled }: { message: Message; data: Conversation; simulated: boolean; enabled: boolean }) {
  const change = useChange("outreach");
  const [form, setForm] = useState({ to_email: message.to_email, subject: message.subject, body: message.body });
  const [followUps, setFollowUps] = useState(true);
  const first = message.step === 0;
  const dirty = form.to_email !== message.to_email || form.subject !== message.subject || form.body !== message.body;
  const save = () => (dirty ? api.patch(`/outreach/messages/${message.id}`, form) : Promise.resolve());
  const approve = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => save().then(() => api.post(`/outreach/messages/${message.id}/approve`, { follow_ups: first && followUps })), {
      onSuccess: () => toast(t("outreach.conversation.approved")),
    });
  };
  const bind = (key: keyof typeof form) => ({ value: form[key], onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }) });
  return (
    <form onSubmit={approve} className="grid gap-3 rounded-lg border border-line-strong bg-surface p-3.5">
      <div className="flex items-center gap-2 text-sm font-medium">
        {stepLabel(message, data.creator.title)} <Badge tone={STATUS_TONE[message.status]}>{t(`outreach.messageStatus.${message.status}`)}</Badge>
      </div>
      {message.error && <p className="text-sm text-danger">{message.error}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={t("outreach.conversation.to")}>{(id) => <Input id={id} type="email" required {...bind("to_email")} />}</Field>
        <Field label={t("outreach.conversation.subject")}>{(id) => <Input id={id} required maxLength={300} {...bind("subject")} />}</Field>
      </div>
      <Field label={t("outreach.conversation.message")} help={message.step < REPLY_STEP && `${t("outreach.conversation.footer")}: “${data.opt_out.trim()}”`}>
        {(id) => <Textarea id={id} required rows={Math.min(14, Math.max(6, form.body.split("\n").length + 2))} {...bind("body")} />}
      </Field>
      {first && (
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="accent-(--accent)" checked={followUps} onChange={(e) => setFollowUps(e.target.checked)} />
          {t("outreach.conversation.followUps", { days: data.follow_up_days.join(" & ") })}
        </label>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" onClick={() => change.mutate(() => api.delete(`/outreach/messages/${message.id}`))}>
          {t("common.delete")}
        </Button>
        {dirty && <Button onClick={() => change.mutate(save)}>{t("common.save")}</Button>}
        <Button type="submit" variant="primary" icon={<Send className="size-4" />} disabled={!enabled || data.blocked} busy={change.isPending}>
          {t(simulated ? "outreach.conversation.approveDry" : "outreach.conversation.approve")}
        </Button>
      </div>
    </form>
  );
}

function Bubble({ message, data, canEdit }: { message: Message; data: Conversation; canEdit: boolean }) {
  const change = useChange("outreach");
  const incoming = message.direction === "in";
  const queued = message.status === "queued";
  return (
    <article className={clsx("max-w-[92%] rounded-lg border border-line p-3", incoming ? "justify-self-start bg-sunken" : "justify-self-end bg-surface", message.status === "cancelled" && "opacity-60")}>
      <header className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-secondary">
        <span className="font-medium text-ink">{stepLabel(message, data.creator.title)}</span>
        {incoming ? (
          message.classification && <Badge tone={REPLY_TONE[message.classification]}>{t(`outreach.replies.${message.classification}`)}</Badge>
        ) : (
          <Badge tone={STATUS_TONE[message.status]}>{t(`outreach.messageStatus.${message.status}`)}</Badge>
        )}
        {message.quoted_price && <span className="font-medium text-ink">{money(message.quoted_price, message.quoted_currency)}</span>}
        <time>{queued && message.scheduled_at ? t("outreach.conversation.sendsAt", { when: dateTime(message.scheduled_at) }) : ago(message.sent_at ?? message.created_at)}</time>
      </header>
      {!incoming && message.subject && <p className="text-sm font-medium">{message.subject}</p>}
      <p className="text-sm whitespace-pre-wrap [overflow-wrap:anywhere]">{message.body}</p>
      {message.error && <p className="mt-1.5 text-xs text-ink-secondary">{message.error}</p>}
      {queued && canEdit && (
        <Button size="sm" className="mt-2" icon={<Undo2 className="size-3.5" />} onClick={() => change.mutate(() => api.post(`/outreach/messages/${message.id}/cancel`))}>
          {t("outreach.conversation.takeBack")}
        </Button>
      )}
    </article>
  );
}

/** Either a reply that arrived elsewhere, or our own answer (saved as a draft to approve). */
function Composer({ creatorId, kind, onDone }: { creatorId: number; kind: "answer" | "log"; onDone: () => void }) {
  const change = useChange("outreach");
  const [text, setText] = useState("");
  const log = kind === "log";
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => api.post(`/outreach/${creatorId}/${log ? "replies" : "messages"}`, { text }), { onSuccess: onDone });
  };
  return (
    <form onSubmit={submit} className="grid gap-3 rounded-lg border border-line-strong p-3.5">
      <Field label={t(log ? "outreach.conversation.logReply" : "outreach.conversation.writeAnswer")} help={t(log ? "outreach.conversation.logHelp" : "outreach.conversation.answerHelp")}>
        {(id) => <Textarea id={id} required autoFocus value={text} onChange={(e) => setText(e.target.value)} />}
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
        <Button type="submit" variant="primary" busy={change.isPending}>{t(log ? "outreach.conversation.logSave" : "outreach.conversation.answerSave")}</Button>
      </div>
    </form>
  );
}

export function ConversationDialog(props: {
  creatorId: number;
  stages: Stage[];
  simulated: boolean;
  enabled: boolean;
  currency: string;
  onMove: (stage: Stage) => void;
  onBook: () => void;
  onClose: () => void;
}) {
  const { creatorId } = props;
  const canEdit = useCan("REVIEWER");
  const navigate = useNavigate();
  const change = useChange("outreach");
  const [composing, setComposing] = useState<"answer" | "log" | null>(null);
  const [template, setTemplate] = useState("");
  const { data, error, refetch } = useQuery({ queryKey: ["outreach", creatorId], queryFn: () => api.get<Conversation>(`/outreach/${creatorId}`) });
  const { data: templates } = useQuery({ queryKey: ["outreach", "templates"], queryFn: () => api.get<{ items: PitchTemplate[] }>("/outreach/templates") });
  const { data: promos } = useQuery({ queryKey: ["promos"], queryFn: () => api.get<{ items: Promo[]; results: PromoResult[] }>("/promos"), enabled: !!data?.promo_id });
  const promo = promos?.items.find((item) => item.id === data?.promo_id);
  const [drawer, openDrawer] = useLeadDrawer();
  const isCreator = data?.creator.platform !== "entity";
  const variants = templates?.items.filter((item) => item.kind === (isCreator ? "initial" : "general") && item.active) ?? [];
  const draftable = !data?.messages.some((m) => m.step === 0 && m.direction === "out" && ["queued", "sending", "sent"].includes(m.status));
  const answered = data?.messages.some((m) => m.direction === "in" && m.classification !== "AUTO_REPLY");
  const hasDraft = data?.messages.some((m) => m.status === "draft" && m.step === 0);
  return (
    <Modal open wide="full" onClose={props.onClose} title={data?.creator.title ?? t("common.loading")}>
      {error && !data ? (
        <LoadError error={error} retry={() => void refetch()} />
      ) : !data ? (
        <PageSkeleton />
      ) : (
        <div className={isCreator ? "grid gap-6 lg:grid-cols-[minmax(0,1fr)_21rem]" : "grid"}>
          <div className="grid min-w-0 content-start gap-3">
            <div className="flex flex-wrap items-center gap-2 text-sm text-ink-secondary">
              <Select aria-label={t("outreach.stage")} disabled={!canEdit} className="max-w-36" value={data.creator.stage} onChange={(e) => props.onMove(e.target.value as Stage)}>
                {props.stages.map((stage) => (
                  <option key={stage} value={stage}>
                    {t(`outreach.stages.${stage}`)}
                  </option>
                ))}
              </Select>
              <span>{t("outreach.conversation.localTime", { time: new Intl.DateTimeFormat(undefined, { timeStyle: "short", timeZone: data.creator.timezone }).format(new Date()) })}</span>
              {data.creator.url && (
                <a href={data.creator.url} target="_blank" rel="noreferrer noopener" className="inline-flex items-center gap-1 hover:text-ink">
                  {t(isCreator ? "outreach.conversation.channel" : "entities.open")} <ExternalLink className="size-3.5" aria-hidden />
                </a>
              )}
              <Button size="sm" variant="ghost" className="ms-auto" icon={<PanelRightOpen className="size-4 rtl:-scale-x-100" />} onClick={() => openDrawer(data.creator.ref)}>
                {t("queue.details")}
              </Button>
              {canEdit && isCreator && (
                <Button size="sm" icon={<CalendarCheck className="size-4" />} onClick={() => (data.promo_id ? void navigate("/outreach?tab=promos") : props.onBook())}>
                  {t(data.promo_id ? "outreach.conversation.viewPromo" : "outreach.conversation.book")}
                </Button>
              )}
            </div>
            {promo && promo.snapshots.length > 0 && (
              <div className="rounded-lg border border-line p-3.5">
                <LinkStatus promo={promo} />
              </div>
            )}
            {data.blocked && <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{t("outreach.conversation.blocked")}</p>}
            {data.messages.map((message) =>
              canEdit && message.direction === "out" && ["draft", "failed"].includes(message.status) ? (
                <Draft key={message.id} message={message} data={data} simulated={props.simulated} enabled={props.enabled} />
              ) : (
                <Bubble key={message.id} message={message} data={data} canEdit={canEdit} />
              ),
            )}
            {!data.messages.length && <Empty mark="envelope-fold" title={t("outreach.conversation.none")}>{t("outreach.conversation.noneHelp")}</Empty>}
            {composing && <Composer creatorId={creatorId} kind={composing} onDone={() => setComposing(null)} />}
            {canEdit && !composing && (
              <div className="flex flex-wrap items-center gap-2">
                {answered ? (
                  <Button icon={<PenLine className="size-4" />} onClick={() => setComposing("answer")}>{t("outreach.conversation.writeAnswer")}</Button>
                ) : draftable && (
                  <>
                    <Button variant={hasDraft ? "secondary" : "primary"} icon={<PenLine className="size-4" />} busy={change.isPending} onClick={() => change.mutate(() => api.post(`/outreach/${creatorId}/draft`, { template_id: Number(template) || null }))}>
                      {t(hasDraft ? "outreach.conversation.rewrite" : "outreach.conversation.write")}
                    </Button>
                    <Select aria-label={t("outreach.conversation.variant")} className="max-w-48" value={template} onChange={(e) => setTemplate(e.target.value)}>
                      <option value="">{t("outreach.conversation.auto")}</option>
                      {variants.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name}
                        </option>
                      ))}
                    </Select>
                  </>
                )}
                <Button variant="ghost" icon={<Reply className="size-4" />} onClick={() => setComposing("log")}>
                  {t("outreach.conversation.logReply")}
                </Button>
              </div>
            )}
          </div>
          {isCreator && <Negotiation key={data.advice?.quote ?? 0} data={data} currency={props.currency} />}
        </div>
      )}
      {drawer}
    </Modal>
  );
}
