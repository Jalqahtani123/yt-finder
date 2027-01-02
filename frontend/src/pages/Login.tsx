import { useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { Mark } from "../components/Logo";
import { ImportButton } from "../components/Transfer";
import { Button, Field, Input } from "../components/ui";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { toast, toastError } from "../lib/toast";

/** Concentric range rings with sample hits: the product's subject, drawn once, here only. */
function RadarArt() {
  const hits = [
    [212, 118, 6], [148, 176, 4], [262, 204, 5], [118, 96, 3], [300, 140, 3], [196, 262, 4], [92, 220, 3],
  ];
  return (
    <svg viewBox="0 0 400 380" className="w-full max-w-md" fill="none" aria-hidden>
      {[50, 95, 140, 185].map((r) => (
        <circle key={r} cx="200" cy="190" r={r} stroke="var(--border-strong)" strokeOpacity={1.1 - r / 210} />
      ))}
      <path d="M200 190 L200 5 A185 185 0 0 1 331 59 Z" fill="var(--accent)" fillOpacity="0.1" />
      <path d="M200 190 L331 59" stroke="var(--accent)" strokeWidth="1.5" />
      {hits.map(([x, y, r]) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill={r > 4 ? "var(--accent)" : "var(--ink-muted)"} />
      ))}
      <circle cx="200" cy="190" r="3" fill="var(--ink-primary)" />
    </svg>
  );
}

function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_minmax(26rem,34rem)]">
      <header className="hidden flex-col justify-between border-e border-line bg-sunken p-10 lg:flex">
        <div className="flex items-center gap-2.5 font-semibold">
          <Mark /> {t("common.app")}
        </div>
        <div className="mx-auto grid place-items-center">
          <RadarArt />
        </div>
        <div className="max-w-lg">
          <p className="text-3xl font-semibold tracking-tight">{t("onboarding.setupTitle")}</p>
          <p className="mt-2 text-ink-secondary">{t("onboarding.setupLead")}</p>
        </div>
      </header>
      <main className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex items-center gap-2.5 font-semibold lg:hidden">
            <Mark /> {t("common.app")}
          </div>
          {children}
        </div>
      </main>
    </div>
  );
}

interface ResetFile {
  file: string;
  folder: string;
  minutes: number;
}

/** The code is in a file that only someone with access to the data folder can read. */
function ResetForm({ where, username, onBack, onDone }: { where: ResetFile; username: string; onBack: () => void; onDone: () => Promise<void> }) {
  const [code, setCode] = useState("");
  const [account, setAccount] = useState(username);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await api.post("/auth/reset", { code, password, username: account });
      toast(t("onboarding.forgot.done"));
      await onDone();
    } catch (error) {
      toastError(error);
      setBusy(false);
    }
  };
  const again = async () => {
    try {
      await api.post("/auth/reset/request", { username: account });
      toast(t("onboarding.forgot.sent"), "info");
    } catch (error) {
      toastError(error);
    }
  };
  return (
    <>
      <h1 className="text-2xl font-semibold tracking-tight">{t("onboarding.forgot.title")}</h1>
      <p className="mt-1 text-ink-secondary">{t("onboarding.forgot.lead", { file: where.file, minutes: where.minutes })}</p>
      <p className="mt-3 rounded-md bg-sunken px-3 py-2.5 text-sm">
        {where.folder ? (
          <>
            {t("onboarding.forgot.folder")} <code className="font-mono text-xs break-all">{where.folder}</code>. {t(where.folder === "/data" ? "onboarding.forgot.docker" : "onboarding.forgot.desktop")}
          </>
        ) : (
          t("onboarding.forgot.other")
        )}
      </p>
      <form className="mt-5 grid gap-(--card-gap)" onSubmit={(event) => void submit(event)}>
        <Field label={t("onboarding.forgot.code")}>
          {(id) => <Input id={id} required autoFocus autoComplete="one-time-code" spellCheck={false} className="font-mono uppercase" value={code} onChange={(event) => setCode(event.target.value)} />}
        </Field>
        <Field label={t("onboarding.forgot.account")} help={t("onboarding.forgot.accountHelp")}>
          {(id) => <Input id={id} autoComplete="username" value={account} onChange={(event) => setAccount(event.target.value)} />}
        </Field>
        <Field label={t("onboarding.forgot.password")} help={t("onboarding.passwordHelp")}>
          {(id) => <Input id={id} type="password" required minLength={10} autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} />}
        </Field>
        <Button type="submit" variant="primary" busy={busy}>
          {t("onboarding.forgot.submit")}
        </Button>
      </form>
      <div className="mt-4 flex justify-between gap-3 text-sm">
        <button type="button" className="text-accent hover:underline" onClick={onBack}>
          {t("onboarding.forgot.back")}
        </button>
        <button type="button" className="text-accent hover:underline" onClick={() => void again()}>
          {t("onboarding.forgot.again")}
        </button>
      </div>
    </>
  );
}

export default function Login({ setup }: { setup: boolean }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"form" | "demo" | "forgot" | null>(null);
  const [reset, setReset] = useState<ResetFile>();

  const finish = async (path: string) => {
    await client.invalidateQueries();
    void navigate(path);
  };

  const submit = async () => {
    setBusy("form");
    try {
      await api.post(setup ? "/auth/setup" : "/auth/login", { username, password });
      await finish(setup ? "/onboarding" : "/");
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(null);
    }
  };

  const demo = async () => {
    setBusy("demo");
    try {
      const made = await api.post<{ generated_password: string | null }>("/onboarding/demo", {});
      await finish("/");
      if (made.generated_password) toast(t("onboarding.demoPassword", { password: made.generated_password }), "info");
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(null);
    }
  };

  const forgot = async () => {
    setBusy("forgot");
    try {
      setReset(await api.post<ResetFile>("/auth/reset/request", { username }));
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(null);
    }
  };

  if (reset) {
    return (
      <AuthLayout>
        <ResetForm where={reset} username={username} onBack={() => setReset(undefined)} onDone={() => finish("/")} />
      </AuthLayout>
    );
  }
  return (
    <AuthLayout>
      <h1 className="text-2xl font-semibold tracking-tight">{t(setup ? "onboarding.createOwner" : "onboarding.signIn")}</h1>
      {setup && <p className="mt-1 text-ink-secondary">{t("onboarding.createOwnerHelp")}</p>}
      <form
        className="mt-6 grid gap-(--card-gap)"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        <Field label={t("onboarding.username")}>
          {(id) => <Input id={id} autoFocus required minLength={setup ? 3 : 1} autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />}
        </Field>
        <Field label={t("onboarding.password")} help={setup ? t("onboarding.passwordHelp") : undefined}>
          {(id) => (
            <Input id={id} type="password" required minLength={setup ? 10 : 1} autoComplete={setup ? "new-password" : "current-password"} value={password} onChange={(e) => setPassword(e.target.value)} />
          )}
        </Field>
        <Button type="submit" variant="primary" busy={busy === "form"}>
          {t(setup ? "onboarding.createAccount" : "onboarding.signIn")}
        </Button>
      </form>
      {!setup && (
        <button type="button" className="mt-4 text-sm text-accent hover:underline" disabled={!!busy} onClick={() => void forgot()}>
          {t("onboarding.forgot.link")}
        </button>
      )}
      {setup && (
        <>
          <div className="my-5 flex items-center gap-3 text-sm text-ink-muted before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
            {t("onboarding.or")}
          </div>
          <Button className="w-full" busy={busy === "demo"} onClick={() => void demo()}>
            {t("onboarding.tryDemo")}
          </Button>
          <p className="mt-2 flex items-center justify-center gap-1.5 text-sm text-ink-secondary">
            <ShieldCheck className="size-3.5" aria-hidden />
            {t("onboarding.tryDemoHelp")}
          </p>
          <div className="mt-4">
            <ImportButton fresh />
          </div>
        </>
      )}
    </AuthLayout>
  );
}
