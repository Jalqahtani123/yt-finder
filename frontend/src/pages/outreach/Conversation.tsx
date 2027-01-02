import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { CalendarCheck, ExternalLink, PanelRightOpen, PenLine, Reply, Undo2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { useLeadDrawer } from "../../components/LeadDrawer";
import { LinkStatus } from "../../components/LinkStatus";
import { Badge, Button, Field, PageSkeleton, Select, Textarea } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { ago, dateTime, money } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan, useWorkspace } from "../../lib/session";
import type { Conversation, Message, PitchTemplate, Promo, PromoResult, Stage } from "../../lib/types";
import { useChange } from "../../lib/useChange";
import { Composer } from "./Composer";
import { Negotiation } from "./Negotiation";
import { BookDialog } from "./PromoForms";
import { REPLY_TONE } from "./tones";

const STATUS_TONE = { draft: "accent", queued: "warning", sending: "warning", sent: "positive", simulated: "positive", failed: "danger", cancelled: "neutral", received: "neutral" } as const;
const REPLY_STEP = 10;

function stepLabel(message: Message, name: string) {
  if (message.direction === "in") return t("outreach.conversation.from", { name });
  if (message.step === 0) return t("outreach.conversation.first");
  return message.step >= REPLY_STEP ? t("outreach.conversation.answer") : t("outreach.conversation.followUp", { n: message.step });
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
function TextForm({ creatorId, kind, onDone }: { creatorId: number; kind: "answer" | "log"; onDone: () => void }) {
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
        {(id) => <Textarea id={id} required autoFocus value={text} onChange={(event) => setText(event.target.value)} />}
      </Field>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
        <Button type="submit" variant="primary" busy={change.isPending}>{t(log ? "outreach.conversation.logSave" : "outreach.conversation.answerSave")}</Button>
      </div>
    </form>
  );
}

/** Everything written between us and one lead. It opens over any page and needs nothing but the lead. */
export function ConversationDialog({ creatorId, onClose }: { creatorId: number; onClose: () => void }) {
  const canEdit = useCan("REVIEWER");
  const currency = useWorkspace()?.currency ?? "USD";
  const navigate = useNavigate();
  const change = useChange("outreach", "promos");
  const [composing, setComposing] = useState<"answer" | "log" | null>(null);
  const [booking, setBooking] = useState(false);
  const [template, setTemplate] = useState("");
  const [drawer, openDrawer] = useLeadDrawer();
  const { data, error, refetch } = useQuery({ queryKey: ["outreach", creatorId], queryFn: () => api.get<Conversation>(`/outreach/${creatorId}`) });
  const { data: templates } = useQuery({ queryKey: ["outreach", "templates"], queryFn: () => api.get<{ items: PitchTemplate[] }>("/outreach/templates") });
  const { data: promos } = useQuery({ queryKey: ["promos"], queryFn: () => api.get<{ items: Promo[]; results: PromoResult[] }>("/promos"), enabled: !!data?.promo_id });
  const promo = promos?.items.find((item) => item.id === data?.promo_id);
  const isCreator = data?.creator.platform !== "entity";
  const variants = templates?.items.filter((item) => item.kind === (isCreator ? "initial" : "general") && item.active) ?? [];
  const draftable = !data?.messages.some((m) => m.step === 0 && m.direction === "out" && ["queued", "sending", "sent"].includes(m.status));
  const answered = data?.messages.some((m) => m.direction === "in" && m.classification !== "AUTO_REPLY");
  const hasDraft = data?.messages.some((m) => m.status === "draft" && m.step === 0);
  const move = (stage: Stage) => {
    if (stage === "booked" && isCreator && !data?.promo_id) setBooking(true);
    else change.mutate(() => api.patch(`/outreach/${creatorId}/stage`, { stage }));
  };
  const close = () => {
    onClose();
    void navigate("/outreach?tab=promos");
  };
  return (
    <Modal open wide="full" onClose={onClose} title={data?.creator.title ?? t("common.loading")}>
      {error && !data ? (
        <LoadError error={error} retry={() => void refetch()} />
      ) : !data ? (
        <PageSkeleton />
      ) : (
        <div className={isCreator ? "grid gap-6 lg:grid-cols-[minmax(0,1fr)_21rem]" : "grid"}>
          <div className="grid min-w-0 content-start gap-3">
            <div className="flex flex-wrap items-center gap-2 text-sm text-ink-secondary">
              <Select aria-label={t("outreach.stage")} disabled={!canEdit} className="max-w-36" value={data.creator.stage} onChange={(event) => move(event.target.value as Stage)}>
                {data.stages.map((stage) => (
                  <option key={stage} value={stage}>
                    {t(`outreach.stages.${stage}`)}
                  </option>
                ))}
              </Select>
              {data.creator.url && (
                <a href={data.creator.url} target="_blank" rel="noreferrer noopener" className="tap inline-flex items-center gap-1 hover:text-ink">
                  {t(isCreator ? "outreach.conversation.channel" : "entities.open")} <ExternalLink className="size-3.5" aria-hidden />
                </a>
              )}
              <Button size="sm" variant="ghost" className="ms-auto" icon={<PanelRightOpen className="size-4 rtl:-scale-x-100" />} onClick={() => openDrawer(data.creator.ref)}>
                {t("queue.details")}
              </Button>
              {isCreator && <Needs role="REVIEWER">
                <Button size="sm" icon={<CalendarCheck className="size-4" />} onClick={() => (data.promo_id ? close() : setBooking(true))}>
                  {t(data.promo_id ? "outreach.conversation.viewPromo" : "outreach.conversation.book")}
                </Button>
              </Needs>}
            </div>
            {promo && promo.snapshots.length > 0 && (
              <div className="rounded-lg border border-line p-3.5">
                <LinkStatus promo={promo} />
              </div>
            )}
            {data.blocked && <p className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">{t("outreach.conversation.blocked")}</p>}
            {data.messages.map((message) =>
              canEdit && message.direction === "out" && ["draft", "failed"].includes(message.status) ? (
                <Composer key={message.id} message={message} thread={data} title={<>{stepLabel(message, data.creator.title)} <Badge tone={STATUS_TONE[message.status]}>{t(`outreach.messageStatus.${message.status}`)}</Badge></>} />
              ) : (
                <Bubble key={message.id} message={message} data={data} canEdit={canEdit} />
              ),
            )}
            {!data.messages.length && <Empty mark="envelope-fold" title={t("outreach.conversation.none")}>{t("outreach.conversation.noneHelp")}</Empty>}
            {composing && <TextForm creatorId={creatorId} kind={composing} onDone={() => setComposing(null)} />}
            {!composing && <Needs role="REVIEWER">
              <div className="flex flex-wrap items-center gap-2">
                {answered ? (
                  <Button icon={<PenLine className="size-4" />} onClick={() => setComposing("answer")}>{t("outreach.conversation.writeAnswer")}</Button>
                ) : draftable && (
                  <>
                    <Button variant={hasDraft ? "secondary" : "primary"} icon={<PenLine className="size-4" />} busy={change.isPending} onClick={() => change.mutate(() => api.post(`/outreach/${creatorId}/draft`, { template_id: Number(template) || null }))}>
                      {t(hasDraft ? "outreach.conversation.rewrite" : "outreach.conversation.write")}
                    </Button>
                    <Select aria-label={t("outreach.conversation.variant")} className="max-w-48" value={template} onChange={(event) => setTemplate(event.target.value)}>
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
            </Needs>}
          </div>
          {isCreator && <Negotiation key={data.advice?.quote ?? 0} data={data} currency={currency} />}
        </div>
      )}
      {drawer}
      {booking && data && <BookDialog creator={data.creator} suggested={data.advice && data.advice.currency === currency ? data.advice.quote : null} onClose={() => setBooking(false)} />}
    </Modal>
  );
}
