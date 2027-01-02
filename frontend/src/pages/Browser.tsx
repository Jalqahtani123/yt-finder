import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowRight, Ban, ChevronLeft, ChevronRight, CircleAlert, CircleCheck, Eye, Hand, Lock, Mail, MessageCircle, MessageCircleReply, MousePointerClick, Pause, Play, ShieldQuestion, Square } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type MouseEvent, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import { AiCursor, AskBox, Highlight, usePointing, VIEW, YourCursor, type Spot } from "../components/CoBrowse";
import { DryRunNote } from "../components/DryRunNote";
import { Needs } from "../components/Needs";
import { PageHeader } from "../components/Shell";
import { SplitPaneResizer, usePane } from "../components/SplitPaneResizer";
import { Trouble } from "../components/Trouble";
import { Empty, LoadError } from "../components/Empty";
import { Badge, Button, Disclosure, IconButton, Input, PageSkeleton, Panel, Skeleton } from "../components/ui";
import { useMedia } from "../hooks/useMedia";
import { api } from "../lib/api";
import { typeName } from "../lib/entities";
import { ago, clock } from "../lib/format";
import { t } from "../lib/i18n";
import { useLiveBrowser } from "../lib/liveBrowser";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { BrowserDetail, BrowserStatus, BrowserStep, BrowserSummary, Creator, Entity, Found, PagePoint } from "../lib/types";

const FINISHED: BrowserStatus[] = ["done", "stopped", "failed"];
const TONE = { starting: "neutral", running: "accent", paused: "warning", human: "accent", needs_human: "warning", listening: "positive", done: "positive", stopped: "neutral", failed: "danger" } as const;
const ICON: Record<BrowserStep["kind"], ReactNode> = {
  navigate: <ArrowRight className="size-4" />,
  look: <Eye className="size-4" />,
  click: <MousePointerClick className="size-4" />,
  found: <Mail className="size-4 text-positive" />,
  captcha: <ShieldQuestion className="size-4 text-warning" />,
  human: <Hand className="size-4 text-accent" />,
  blocked: <Ban className="size-4 text-danger" />,
  error: <CircleAlert className="size-4 text-danger" />,
  ask: <MessageCircle className="size-4 text-accent" />,
  answer: <MessageCircleReply className="size-4 text-warning" />,
  done: <CircleCheck className="size-4 text-positive" />,
  stopped: <Square className="size-4" />,
  failed: <CircleAlert className="size-4 text-danger" />,
};

const StatusBadge = ({ status }: { status: BrowserStatus }) => <Badge tone={TONE[status]}>{t(`browser.statuses.${status}`)}</Badge>;

interface FrameProps {
  url: string;
  image?: string;
  box?: BrowserStep["box"];
  status: ReactNode;
  /** A person is at the controls: their input goes to the page. */
  onAct?: (event: Record<string, unknown>) => void;
  /** The AI is at the controls: a click marks a spot to ask about. */
  onPoint?: (spot: Spot) => void;
  onRest?: (spot: Spot) => void;
  rest?: Spot;
  points?: PagePoint[];
  cursor?: ReactNode;
  children?: ReactNode;
}

function Frame({ url, image, box, status, onAct, onPoint, onRest, rest, points = [], cursor, children }: FrameProps) {
  const surface = useRef<HTMLDivElement>(null);
  const timer = useRef(0);
  const [mouse, setMouse] = useState<Spot>();
  const active = !!(onAct ?? onPoint);
  const point = (event: { clientX: number; clientY: number }) => {
    const rect = surface.current!.getBoundingClientRect();
    return { x: ((event.clientX - rect.left) / rect.width) * VIEW.width, y: ((event.clientY - rect.top) / rect.height) * VIEW.height };
  };
  useEffect(() => () => window.clearTimeout(timer.current), []);
  useEffect(() => {
    const node = surface.current;
    if (!node || !onAct) return;
    // React attaches wheel listeners as passive, which cannot stop the outer page from scrolling.
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      onAct({ type: "scroll", ...point(event), dy: event.deltaY });
    };
    node.addEventListener("wheel", wheel, { passive: false });
    return () => node.removeEventListener("wheel", wheel);
  }, [onAct]);
  const you = mouse ?? (onPoint && rest);
  const move = (spot: Spot) => {
    setMouse(spot);
    window.clearTimeout(timer.current);
    if (onRest) timer.current = window.setTimeout(() => onRest(spot), 400);
  };
  const keys = (event: KeyboardEvent) => {
    if (event.metaKey || event.ctrlKey || event.altKey || event.key === "Tab") return;
    if (onAct) {
      event.preventDefault();
      return onAct(event.key.length === 1 ? { type: "text", text: event.key } : { type: "key", key: event.key });
    }
    const from = you ?? { x: VIEW.width / 2, y: VIEW.height / 2 };
    const step = { ArrowLeft: [-20, 0], ArrowRight: [20, 0], ArrowUp: [0, -20], ArrowDown: [0, 20] }[event.key];
    if (!onPoint || (!step && event.key !== "Enter")) return;
    event.preventDefault();
    if (step) move({ x: Math.min(VIEW.width - 1, Math.max(0, from.x + step[0])), y: Math.min(VIEW.height - 1, Math.max(0, from.y + step[1])) });
    else onPoint(from);
  };
  return (
    <div className="overflow-hidden rounded-lg border border-line bg-surface">
      <div className="flex h-11 items-center gap-2.5 border-b border-line px-3">
        <span className="flex min-w-0 flex-1 items-center gap-2 rounded-md bg-sunken px-2.5 py-1 font-mono text-xs text-ink-secondary">
          <Lock className="size-3 shrink-0" aria-hidden />
          <span className="truncate">{url}</span>
        </span>
        {status}
      </div>
      <div
        ref={surface}
        data-page
        role={active ? "application" : "img"}
        aria-label={t("browser.page")}
        tabIndex={active ? 0 : -1}
        className={clsx("relative overflow-hidden bg-sunken outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-inset", active && "[@media(hover:hover)]:cursor-none", onAct && "ring-2 ring-accent ring-inset")}
        style={{ aspectRatio: `${VIEW.width} / ${VIEW.height}` }}
        onPointerMove={(event) => active && event.pointerType !== "touch" && move(point(event))}
        onPointerLeave={() => {
          window.clearTimeout(timer.current);
          setMouse(undefined);
        }}
        onClick={(event: MouseEvent) => {
          if (onAct) {
            surface.current?.focus();
            onAct({ type: "click", ...point(event) });
          } else onPoint?.(point(event));
        }}
        onKeyDown={keys}
      >
        {image ? <img src={image} alt="" draggable={false} className="size-full select-none" /> : children}
        {image && box && <Highlight key={`${box.x},${box.y},${box.w}`} box={box} />}
        {image && points.map((item, index) => <Highlight key={item.id} box={item.box} tone="you" label={index + 1} />)}
        {image && cursor}
        {image && active && you && <YourCursor {...you} resting={!mouse} />}
      </div>
    </div>
  );
}

function ThoughtLog({ steps, current, onPick }: { steps: BrowserStep[]; current?: number; onPick?: (n: number) => void }) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const node = list.current;
    if (!node) return;
    const active = current === undefined ? node.lastElementChild : node.children[current - 1];
    if (active instanceof HTMLElement) node.scrollTo({ top: active.offsetTop - node.clientHeight / 2 });
  }, [steps.length, current]);
  return (
    <ol ref={list} aria-live="polite" className="scroll-slim relative max-h-72 overflow-y-auto border-t border-line lg:max-h-none lg:min-h-0 lg:flex-1">
      {steps.map((step) => (
        <li key={step.n} className="border-b border-line last:border-0">
          <button
            type="button"
            disabled={!onPick}
            onClick={() => onPick?.(step.n)}
            className={clsx("flex w-full gap-2.5 row text-start disabled:cursor-default", onPick && "hover:bg-sunken", current === step.n && "bg-sunken")}
          >
            <span className="mt-px shrink-0 text-ink-muted">{ICON[step.kind]}</span>
            <span className="min-w-0 flex-1 break-words">{step.text}</span>
            <time className="tnum shrink-0 text-xs leading-5 text-ink-muted" dateTime={step.at}>
              {clock(step.at)}
            </time>
          </button>
        </li>
      ))}
    </ol>
  );
}

function Findings({ findings }: { findings: BrowserSummary["findings"] }) {
  const rows = [...(findings.emails ?? []), findings.discord, findings.twitter && `x.com/${findings.twitter}`, findings.instagram && `instagram.com/${findings.instagram}`, findings.phone].filter(Boolean);
  return (
    <div className="row">
      <h3 className="font-semibold">{t("browser.findings")}</h3>
      {rows.length ? rows.map((row) => <p key={row} className="mt-1 break-all">{row}</p>) : <p className="mt-1 text-ink-secondary">{t("browser.nothingFound")}</p>}
    </div>
  );
}

const subjectOf = (session: Pick<BrowserSummary, "creator" | "entity">) =>
  session.creator ? { title: session.creator.title, to: `/queue?creator=${session.creator.id}` } : session.entity ? { title: session.entity.title, to: `/queue?type=${session.entity.entity_type}&entity=${session.entity.id}` } : null;

function Split({ main, side, subject }: { main: ReactNode; side: ReactNode; subject: ReturnType<typeof subjectOf> }) {
  const pane = usePane("browser");
  return (
    <div style={pane.style} className="grid gap-(--card-gap) grid-cols-[minmax(0,1fr)] lg:grid-cols-[minmax(0,1fr)_auto_var(--pane)] lg:gap-x-0">
      <div className="grid grid-cols-[minmax(0,1fr)] content-start gap-3">{main}</div>
      <SplitPaneResizer className="max-lg:hidden" pane="end" label={t("browser.resize")} width={pane.width} onResize={pane.resize} onReset={pane.reset} />
      <div className="relative">
        <Panel
          flush
          title={t("browser.log")}
          actions={
            subject && (
              <Link to={subject.to} className="tap inline-flex max-w-36 text-sm text-accent hover:underline">
                <span className="truncate">{subject.title}</span>
              </Link>
            )
          }
          className="[&>div]:flex [&>div]:flex-col lg:absolute lg:inset-0 lg:flex lg:flex-col lg:[&>div]:min-h-0 lg:[&>div]:flex-1">
          {side}
        </Panel>
      </div>
    </div>
  );
}

function Live({ session }: { session: BrowserSummary }) {
  const client = useQueryClient();
  const allowed = useCan("REVIEWER");
  const roomy = useMedia("(min-width: 64rem)");
  const refresh = useCallback(() => void client.invalidateQueries({ queryKey: ["browser"] }), [client]);
  const { state, frame, cursor, send } = useLiveBrowser(session.id, refresh);
  const [text, setText] = useState("");
  const control = useMutation({ mutationFn: (action: string) => api.post(`/browser/sessions/${session.id}/${action}`), onError: toastError });
  const status = state?.status ?? session.status;
  const steps = state?.steps ?? [];
  const person = status === "human" || status === "needs_human";
  const hands = allowed && person;
  const url = state?.url ?? session.current_url;
  const pointing = usePointing(session.id, url);
  const askable = allowed && (status === "running" || status === "paused" || status === "listening");
  const point = async (spot: Spot) => {
    await pointing.add(spot);
    if (matchMedia("(hover: hover)").matches) document.getElementById("ask-ai")?.focus({ preventScroll: true });
  };
  const button = (action: string, label: string, icon: ReactNode, variant?: "primary") => (
    <Button size="sm" variant={variant} icon={icon} disabled={control.isPending} onClick={() => control.mutate(action)}>
      {label}
    </Button>
  );
  // On a phone it is right under the page, where the tap was.
  const ask = (
    <Needs role="REVIEWER">
      <AskBox sessionId={session.id} pointing={pointing} blocked={!askable} framed={!roomy} />
    </Needs>
  );
  return (
    <Split
      subject={subjectOf(session)}
      main={
        <>
          <Frame
            url={url}
            image={frame}
            box={person ? steps.at(-1)?.box : cursor?.box}
            status={<StatusBadge status={status} />}
            onAct={hands ? send : undefined}
            onPoint={askable ? (spot) => void point(spot) : undefined}
            onRest={askable ? pointing.setRest : undefined}
            rest={pointing.rest}
            points={askable ? pointing.points : []}
            cursor={cursor && !person && <AiCursor cursor={cursor} paused={status === "paused"} />}
          >
            <span className="absolute inset-0 grid place-items-center text-ink-secondary" role="status">
              {t("browser.connecting")}
            </span>
          </Frame>
          {!roomy && ask}
          <Needs role="REVIEWER">
            <div className="flex flex-wrap items-center gap-2">
              {status === "running" && button("pause", t("browser.pause"), <Pause className="size-4" />)}
              {status === "paused" && button("resume", t("browser.resume"), <Play className="size-4" />, "primary")}
              {hands ? button("resume", t("browser.handBack"), <Play className="size-4" />, "primary") : button("take_control", t("browser.takeControl"), <Hand className="size-4" />)}
              {button("stop", t(status === "listening" ? "browser.close" : "browser.stop"), <Square className="size-3.5" />)}
              {hands && (
                <form
                  className="ms-auto flex gap-2 max-sm:w-full"
                  onSubmit={(event) => {
                    event.preventDefault();
                    if (text) send({ type: "text", text });
                    setText("");
                  }}
                >
                  <Input value={text} placeholder={t("browser.typeHere")} aria-label={t("browser.typeHere")} onChange={(event) => setText(event.target.value)} />
                  <Button size="sm" type="submit">
                    {t("browser.send")}
                  </Button>
                  <Button size="sm" onClick={() => send({ type: "key", key: "Enter" })}>
                    {t("browser.enter")}
                  </Button>
                </form>
              )}
            </div>
          </Needs>
          {hands && <p className="text-sm text-ink-secondary">{t(status === "needs_human" ? "browser.captchaHint" : "browser.humanHint")}</p>}
          {askable && <p className="text-sm text-ink-secondary">{t("browser.pointHint")}</p>}
        </>
      }
      side={
        <>
          <ThoughtLog steps={steps} />
          <div className="border-t border-line">
            <Findings findings={state?.findings ?? {}} />
          </div>
          {roomy && ask}
        </>
      }
    />
  );
}

interface Target {
  creator_id?: number;
  entity_id?: number;
  url?: string;
}

function Replay({ id, onAgain }: { id: number; onAgain: (target: Target) => void }) {
  const { data, error, refetch } = useQuery({ queryKey: ["browser", "session", id], queryFn: () => api.get<BrowserDetail>(`/browser/sessions/${id}`) });
  const [picked, setStep] = useState<number>();
  const [playing, setPlaying] = useState(false);
  const total = data?.steps.length ?? 0;
  const step = picked ?? data?.steps.findLast((item) => item.kind === "found")?.n ?? Math.max(1, total); // open on the best find
  const advancing = playing && step < total;
  useEffect(() => {
    if (!advancing) return;
    const timer = setTimeout(() => setStep(step + 1), 1100);
    return () => clearTimeout(timer);
  }, [advancing, step]);
  if (error) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <Skeleton className="h-96" />;
  const current = data.steps[step - 1];
  const image = current?.shot ? `/api/browser/sessions/${id}/snapshots/${current.shot}.jpg` : undefined;
  const pick = (n: number) => {
    setPlaying(false);
    setStep(n);
  };
  return (
    <Split
      subject={subjectOf(data)}
      main={
        <>
          {data.problem === "no_browser" && <Trouble kind="noBrowser" />}
          <Frame url={current?.url ?? data.current_url} image={image} box={current?.box} status={<StatusBadge status={data.status} />}>
            <span className="absolute inset-0 grid place-items-center px-6 text-center text-ink-secondary">{(!data.problem && data.error) || t("browser.noShot")}</span>
          </Frame>
          <div className="flex flex-wrap items-center gap-2">
            <IconButton
              label={t("browser.replay")}
              disabled={total < 2}
              onClick={() => {
                if (step >= total) setStep(1);
                setPlaying(!advancing);
              }}
            >
              {advancing ? <Pause className="size-4" /> : <Play className="size-4" />}
            </IconButton>
            <IconButton label={t("browser.previous")} disabled={step <= 1} onClick={() => pick(step - 1)}>
              <ChevronLeft className="size-4" />
            </IconButton>
            <input type="range" min={1} max={Math.max(1, total)} value={step} aria-label={t("browser.replay")} className="min-w-24 flex-1 accent-(--accent)" onChange={(event) => pick(Number(event.target.value))} />
            <IconButton label={t("browser.next")} disabled={step >= total} onClick={() => pick(step + 1)}>
              <ChevronRight className="size-4" />
            </IconButton>
            <span className="text-sm text-ink-secondary tnum">{t("browser.step", { n: Math.min(step, total), total })}</span>
            {(data.creator || data.entity) && (
              <Needs role="REVIEWER">
                <Button size="sm" onClick={() => onAgain(data.creator ? { creator_id: data.creator.id } : { entity_id: data.entity!.id })}>
                  {t("browser.again")}
                </Button>
              </Needs>
            )}
          </div>
        </>
      }
      side={
        <>
          <ThoughtLog steps={data.steps} current={step} onPick={pick} />
          <div className="border-t border-line">
            <Findings findings={data.findings} />
          </div>
        </>
      }
    />
  );
}

const targetOf = (item: Found): Target => (item.entity_type === "creator" ? { creator_id: item.id } : { entity_id: item.id });

function StartForm({ busy, onStart, initial }: { busy: boolean; onStart: (body: Target) => void; initial?: Target & { title: string } }) {
  const [text, setText] = useState("");
  const isUrl = /^https?:\/\//i.test(text.trim());
  const search = useQuery({
    queryKey: ["entities", "search", text.trim().toLowerCase()],
    queryFn: () => api.get<Found[]>(`/entities/search?q=${encodeURIComponent(text.trim())}`),
    enabled: text.trim().length > 1 && !isUrl,
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (isUrl) onStart({ url: text.trim() });
    else if (search.data?.[0]) onStart(targetOf(search.data[0]));
    else if (!text && initial) onStart({ creator_id: initial.creator_id, entity_id: initial.entity_id });
  };
  return (
    <form onSubmit={submit} className="relative mb-4 flex max-w-2xl gap-2">
      <div className="relative min-w-0 flex-1">
        <Input id="browser-pick" value={text} placeholder={initial ? initial.title : `${t("browser.pickPlaceholder")}, ${t("browser.orUrl")}`} aria-label={t("browser.pick")} onChange={(event) => setText(event.target.value)} />
        {!!search.data?.length && !isUrl && text.trim().length > 1 && (
          <ul className="rise absolute inset-x-0 top-10 z-10 rounded-lg border border-line bg-elevated p-1 shadow-pop">
            {search.data.map((item) => (
              <li key={item.ref}>
                <button
                  type="button"
                  className="flex w-full justify-between gap-3 rounded-md px-3 py-2 text-start text-base hover:bg-sunken"
                  onClick={() => {
                    setText("");
                    onStart(targetOf(item));
                  }}
                >
                  <span className="truncate">{item.title}</span>
                  <span className="truncate text-ink-muted">{item.subtitle || typeName(item.entity_type, undefined, true)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <Button type="submit" variant="primary" busy={busy} disabled={!isUrl && !search.data?.length && !(initial && !text)}>
        {t("browser.start")}
      </Button>
    </form>
  );
}

export default function Browser() {
  const client = useQueryClient();
  const allowed = useCan("REVIEWER");
  const [params, setParams] = useSearchParams();
  const creatorId = params.get("creator");
  const entityId = params.get("entity");
  const { data, error, refetch } = useQuery({
    queryKey: ["browser"],
    queryFn: () => api.get<{ enabled: boolean; cache_days: number; allowlist: string[]; sessions: BrowserSummary[] }>("/browser/sessions"),
  });
  const creator = useQuery({ queryKey: ["creators", "one", creatorId], queryFn: () => api.get<Creator>(`/creators/${creatorId}`), enabled: !!creatorId });
  const entity = useQuery({ queryKey: ["entities", "one", entityId], queryFn: () => api.get<Entity>(`/entities/${entityId}`), enabled: !!entityId });
  const initial = creator.data ? { creator_id: creator.data.id, title: creator.data.title } : entity.data ? { entity_id: entity.data.id, title: entity.data.title } : undefined;
  const start = useMutation({
    mutationFn: (body: Target & { force?: boolean }) => api.post<{ id: number; cached: boolean }>("/browser/sessions", { ...body, keep_open: true }),
    onSuccess: async ({ id, cached }) => {
      if (cached) toast(t("browser.cached", { days: data?.cache_days ?? 30 }), "info");
      await client.invalidateQueries({ queryKey: ["browser"] });
      setParams({ session: String(id) });
    },
    onError: toastError,
  });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const wanted = Number(params.get("session"));
  const session = data.sessions.find((item) => item.id === wanted) ?? (creatorId ? data.sessions.find((item) => item.creator?.id === Number(creatorId)) : entityId ? data.sessions.find((item) => item.entity?.id === Number(entityId)) : data.sessions[0]);
  return (
    <>
      <PageHeader title={t("browser.title")} lead={t("browser.lead")} />
      {!data.enabled && <p className="mb-4 rounded-md bg-warning-soft px-3 py-2 text-sm text-warning">{t("browser.disabled")}</p>}
      <DryRunNote className="mb-4" />
      {data.enabled && (
        <Needs role="REVIEWER">
          <StartForm key={creatorId ?? entityId} initial={initial} busy={start.isPending} onStart={(body) => start.mutate(body)} />
        </Needs>
      )}
      {session ? (
        FINISHED.includes(session.status) ? (
          <Replay key={session.id} id={session.id} onAgain={(target) => start.mutate({ ...target, force: true })} />
        ) : (
          <Live key={session.id} session={session} />
        )
      ) : (
        <Panel>
          <Empty mark="viewport-frame" title={t("browser.standby")} action={allowed && data.enabled && <Button variant="primary" onClick={() => document.getElementById("browser-pick")?.focus()}>{t("browser.start")}</Button>}>
            {t("browser.noneHelp")}
          </Empty>
        </Panel>
      )}
      <div className="mt-6 grid items-start gap-(--card-gap) lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel flush title={t("browser.sessions")}>
          {data.sessions.length ? (
            <ul>
              {data.sessions.map((item) => (
                <li key={item.id} className="border-t border-line">
                  <button
                    type="button"
                    aria-current={item.id === session?.id}
                    onClick={() => {
                      setParams({ session: String(item.id) });
                      window.scrollTo({ top: 0, behavior: "smooth" });
                    }}
                    className={clsx("flex w-full items-center gap-3 px-(--row-px) py-(--row-py) text-start text-base hover:bg-sunken", item.id === session?.id && "bg-sunken")}
                  >
                    <span className="min-w-0 flex-1 truncate font-medium">{item.creator?.title ?? item.entity?.title ?? item.start_url}</span>
                    <span className="text-sm text-ink-secondary max-sm:hidden">{t("browser.steps", { count: item.step_count })}</span>
                    <StatusBadge status={item.status} />
                    <span className="w-20 text-end text-sm text-ink-muted">{ago(item.started_at)}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="border-t border-line px-4 py-6 text-center text-sm text-ink-secondary">{t("browser.none")}</p>
          )}
        </Panel>
        <Disclosure className="rounded-lg border border-line bg-surface row" label={t("browser.allowlist", { count: data.allowlist.length })}>
          <p className="pt-2 leading-relaxed text-ink-secondary">{data.allowlist.join(", ")}</p>
        </Disclosure>
      </div>
    </>
  );
}
