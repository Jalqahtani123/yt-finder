import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AppWindow, Check, CircleDashed, Gamepad2, ShoppingBag, SquarePen, Swords, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { IntegrationForm } from "../components/IntegrationForm";
import { Mark } from "../components/Logo";
import { ThemeSwatches } from "../components/ThemePicker";
import { Button, Field, Input, Skeleton, Textarea } from "../components/ui";
import { usePhone } from "../hooks/useMedia";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { toastError } from "../lib/toast";
import type { IntegrationItem, Preset, Workspace } from "../lib/types";

const ICONS: Record<string, LucideIcon> = {
  swords: Swords, gamepad: Gamepad2, "app-window": AppWindow, "shopping-bag": ShoppingBag, "square-pen": SquarePen,
};
const STEPS = ["niche", "ai", "data", "launch"] as const;
const list = (value: string) => value.split(/[\n,]/).map((v) => v.trim()).filter(Boolean);

function NicheStep({ onDone }: { onDone: (workspace: Workspace) => void }) {
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get<Preset[]>("/presets"), staleTime: Infinity });
  const [preset, setPreset] = useState("gaming");
  const [focus, setFocus] = useState<string[]>([]);
  const [form, setForm] = useState({ name: "", product_name: "", product_pitch: "", product_url: "", sender_name: "", keywords: "", languages: "en", regions: "" });
  const [busy, setBusy] = useState(false);
  const chosen = presets.data?.find((item) => item.id === preset);
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value });

  const submit = async () => {
    setBusy(true);
    try {
      onDone(
        await api.post<Workspace>("/workspaces", {
          name: form.name || form.product_name,
          preset,
          focus,
          product_name: form.product_name,
          product_pitch: form.product_pitch,
          product_url: form.product_url,
          sender_name: form.sender_name,
          keywords: list(form.keywords),
          target_languages: list(form.languages),
          target_regions: list(form.regions),
        }),
      );
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
    }
  };

  if (!presets.data) return <Skeleton className="h-96" />;
  return (
    <form
      className="grid gap-6"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <div role="radiogroup" aria-label={t("onboarding.niche.title")} className="overflow-hidden rounded-lg border border-line bg-surface">
        {presets.data.map((item) => {
          const Icon = ICONS[item.icon] ?? SquarePen;
          const active = item.id === preset;
          return (
            <button
              key={item.id}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => {
                setPreset(item.id);
                setFocus([]);
              }}
              className={clsx("flex w-full items-center gap-3 border-b border-line row text-start transition last:border-0", active ? "bg-accent-soft" : "hover:bg-sunken")}
            >
              <Icon className={clsx("size-5 shrink-0", active ? "text-accent" : "text-ink-muted")} aria-hidden />
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{item.name}</span>
                <span className="block text-sm text-ink-secondary">{item.description}</span>
              </span>
              {active && <Check className="size-4 shrink-0 text-accent" aria-hidden />}
            </button>
          );
        })}
      </div>
      {!!chosen?.focus_options.length && (
        <fieldset>
          <legend className="mb-2 text-sm font-medium">{t("onboarding.niche.focus")}</legend>
          <div className="flex flex-wrap gap-2">
            {chosen.focus_options.map((option) => {
              const on = focus.includes(option.id);
              return (
                <button
                  key={option.id}
                  type="button"
                  aria-pressed={on}
                  onClick={() => setFocus(on ? focus.filter((id) => id !== option.id) : [...focus, option.id])}
                  className={clsx("press rounded-full border px-3 py-1 text-sm max-md:min-h-11 max-md:px-4", on ? "border-accent bg-accent-soft text-accent" : "border-line-strong text-ink-secondary hover:text-ink")}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </fieldset>
      )}
      <div className="grid gap-(--card-gap) sm:grid-cols-2">
        <Field label={t("onboarding.niche.product")}>{(id) => <Input id={id} required value={form.product_name} onChange={set("product_name")} />}</Field>
        <Field label={`${t("onboarding.niche.url")} (${t("common.optional")})`}>{(id) => <Input id={id} type="url" placeholder="https://" value={form.product_url} onChange={set("product_url")} />}</Field>
        <div className="sm:col-span-2">
          <Field label={t("onboarding.niche.pitch")} help={t("onboarding.niche.pitchHelp")}>{(id) => <Textarea id={id} rows={2} value={form.product_pitch} onChange={set("product_pitch")} />}</Field>
        </div>
        {preset === "custom" && (
          <div className="sm:col-span-2">
            <Field label={t("onboarding.niche.keywords")} help={t("onboarding.niche.keywordsHelp")}>{(id) => <Textarea id={id} required value={form.keywords} onChange={set("keywords")} />}</Field>
          </div>
        )}
        <Field label={t("onboarding.niche.languages")} help={t("onboarding.niche.languagesHelp")}>{(id) => <Input id={id} value={form.languages} onChange={set("languages")} />}</Field>
        <Field label={t("onboarding.niche.regions")} help={t("onboarding.niche.regionsHelp")}>{(id) => <Input id={id} value={form.regions} onChange={set("regions")} />}</Field>
        <Field label={t("onboarding.niche.sender")} help={t("onboarding.niche.senderHelp")}>{(id) => <Input id={id} value={form.sender_name} onChange={set("sender_name")} />}</Field>
        <Field label={`${t("onboarding.niche.name")} (${t("common.optional")})`}>{(id) => <Input id={id} placeholder={form.product_name} value={form.name} onChange={set("name")} />}</Field>
      </div>
      <Button type="submit" variant="primary" busy={busy} className="justify-self-start">
        {t("common.next")}
      </Button>
    </form>
  );
}

function AiStep({ items }: { items: IntegrationItem[] }) {
  const options = items.filter((item) => item.category === "ai");
  const [picked, setPicked] = useState(options.find((item) => item.active)?.id ?? options[0].id);
  const current = options.find((item) => item.id === picked) ?? options[0];
  return (
    <div className="grid gap-5">
      <div role="radiogroup" aria-label={t("onboarding.ai.title")} className="flex flex-wrap gap-2">
        {options.map((item) => (
          <button
            key={item.id}
            type="button"
            role="radio"
            aria-checked={item.id === picked}
            onClick={() => setPicked(item.id)}
            className={clsx("press flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-base max-md:min-h-11", item.id === picked ? "border-accent bg-accent-soft text-accent" : "border-line-strong bg-surface hover:bg-sunken")}
          >
            {item.status === "connected" && <Check className="size-3.5" aria-hidden />}
            {item.name}
          </button>
        ))}
      </div>
      <ConnectCard key={current.id} item={current} />
    </div>
  );
}

function ConnectCard({ item }: { item: IntegrationItem }) {
  return (
    <div className="grid gap-6 rounded-lg border border-line bg-surface p-5 md:grid-cols-[3fr_2fr]">
      <IntegrationForm item={item} />
      <ol className="grid content-start gap-2 text-sm text-ink-secondary md:border-s md:border-line md:ps-6">
        {item.guide.map((step, index) => (
          <li key={step} className="flex gap-2.5">
            <span className="tnum text-ink-muted">{index + 1}</span>
            <span className="min-w-0 break-words">{step}</span>
          </li>
        ))}
        <li>
          <a className="link" href={item.docs_url} target="_blank" rel="noreferrer">
            {new URL(item.docs_url).hostname}
          </a>
        </li>
      </ol>
    </div>
  );
}

function Fact({ ok, children }: { ok: boolean; children: string }) {
  return (
    <li className="flex items-center gap-2.5 row">
      {ok ? <Check className="size-4 text-positive" aria-hidden /> : <CircleDashed className="size-4 text-warning" aria-hidden />}
      {children}
    </li>
  );
}

export default function Onboarding() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const phone = usePhone();
  const [step, setStep] = useState(0);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const integrations = useQuery({
    queryKey: ["integrations"],
    queryFn: () => api.get<IntegrationItem[]>("/integrations"),
    enabled: step > 0,
  });
  const items = integrations.data;
  const youtube = items?.find((item) => item.id === "youtube");
  const ai = items?.find((item) => item.category === "ai" && item.active && item.configured);
  const name = STEPS[step];

  const finish = async (run: boolean) => {
    if (!workspace) return;
    setBusy(run ? "run" : "finish");
    try {
      if (run) await api.post("/engine/run-once");
      await api.patch(`/workspaces/${workspace.id}`, { onboarded: true });
      await client.invalidateQueries();
      void navigate("/");
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(null);
    }
  };

  const demo = async () => {
    setBusy("demo");
    try {
      await api.post("/onboarding/demo", {});
      await client.invalidateQueries();
      void navigate("/");
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(null);
    }
  };

  return (
    <main className="mx-auto min-h-dvh max-w-3xl px-5 py-8">
      <header className="mb-10 flex items-center justify-between gap-(--card-gap)">
        <span className="flex items-center gap-2.5 font-semibold">
          <Mark /> {t("common.app")}
        </span>
        {step === 0 && (
          <Button size="sm" busy={busy === "demo"} onClick={() => void demo()}>
            {t("onboarding.tryDemo")}
          </Button>
        )}
      </header>
      <ol className="mb-8 grid grid-cols-4 gap-2" aria-label={t("onboarding.step", { n: step + 1 })}>
        {STEPS.map((id, index) => (
          <li key={id} aria-current={index === step ? "step" : undefined}>
            <span className={clsx("block h-1 rounded-full transition-colors", index <= step ? "bg-ink" : "bg-line-strong")} />
            <span className={clsx("mt-1.5 block text-sm", index === step ? "font-medium" : "text-ink-muted")}>{t(`onboarding.steps.${id}`)}</span>
          </li>
        ))}
      </ol>
      <h1 className="text-2xl font-semibold tracking-tight">{t(`onboarding.${name}.title`)}</h1>
      <p className="mt-1 mb-6 max-w-xl text-ink-secondary">{t(`onboarding.${name}.lead`)}</p>
      {step === 0 && (
        <NicheStep
          onDone={(made) => {
            setWorkspace(made);
            setStep(1);
            void client.invalidateQueries({ queryKey: ["workspaces"] });
          }}
        />
      )}
      {step > 0 && !items && <Skeleton className="h-64" />}
      {step === 1 && items && <AiStep items={items} />}
      {step === 2 && youtube && (
        <div className="grid gap-5">
          <ConnectCard item={youtube} />
          <div>
            <h2 className="font-medium">{t("onboarding.data.email")}</h2>
            <p className="text-sm text-ink-secondary">{t("onboarding.data.emailHelp")}</p>
          </div>
        </div>
      )}
      {step === 3 && items && (
        <div className="grid gap-6">
          <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
            <Fact ok={!!youtube?.configured}>{t(youtube?.configured ? "onboarding.launch.ready" : "onboarding.launch.missing")}</Fact>
            <Fact ok={!!ai}>{ai ? t("onboarding.launch.aiReady", { provider: ai.name }) : t("onboarding.launch.aiMissing")}</Fact>
            <Fact ok>{t("onboarding.launch.searches", { count: (workspace?.keywords.length ?? 0) * Math.max(1, Math.min(3, workspace?.target_regions.length ?? 0)) })}</Fact>
          </ul>
          {!youtube?.configured && <p className="text-sm text-ink-secondary">{t("onboarding.launch.missingHelp")}</p>}
          <div className="flex flex-wrap gap-2">
            <Button variant="primary" disabled={!youtube?.configured} busy={busy === "run"} onClick={() => void finish(true)}>
              {t("onboarding.launch.run")}
            </Button>
            <Button busy={busy === "finish"} onClick={() => void finish(false)}>
              {t("onboarding.launch.finish")}
            </Button>
          </div>
        </div>
      )}
      {step === 0 && (
        <aside data-bottombar aria-label={t("onboarding.look")} className="sticky bottom-0 -mx-5 mt-8 flex flex-wrap items-center gap-x-4 gap-y-2 border-t border-line bg-canvas px-5 pt-2.5 pb-[max(0.625rem,env(safe-area-inset-bottom))]">
          <span className="text-sm text-ink-secondary max-sm:sr-only">{t("onboarding.look")}</span>
          <ThemeSwatches names={!phone} />
        </aside>
      )}
      {step > 0 && (
        <footer className="mt-8 flex justify-between border-t border-line pt-4">
          <Button variant="ghost" disabled={step === 1} onClick={() => setStep(step - 1)}>
            {t("common.back")}
          </Button>
          {step < 3 && (
            <Button variant={(step === 1 ? ai : youtube?.configured) ? "primary" : "secondary"} onClick={() => setStep(step + 1)}>
              {step === 1 && !ai ? t("onboarding.ai.skip") : t("common.next")}
            </Button>
          )}
        </footer>
      )}
    </main>
  );
}
