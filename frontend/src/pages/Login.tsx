import { useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { Mark } from "../components/Logo";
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
        <circle key={r} cx="200" cy="190" r={r} stroke="var(--line-strong)" strokeOpacity={1.1 - r / 210} />
      ))}
      <path d="M200 190 L200 5 A185 185 0 0 1 331 59 Z" fill="var(--series-1)" fillOpacity="0.1" />
      <path d="M200 190 L331 59" stroke="var(--series-1)" strokeWidth="1.5" />
      {hits.map(([x, y, r]) => (
        <circle key={`${x}-${y}`} cx={x} cy={y} r={r} fill={r > 4 ? "var(--series-1)" : "var(--faint)"} />
      ))}
      <circle cx="200" cy="190" r="3" fill="var(--ink)" />
    </svg>
  );
}

function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <div className="grid min-h-dvh lg:grid-cols-[1fr_minmax(26rem,34rem)]">
      <div className="hidden flex-col justify-between border-r border-line bg-sunken p-10 lg:flex">
        <div className="flex items-center gap-2.5 font-semibold">
          <Mark /> {t("common.app")}
        </div>
        <div className="mx-auto grid place-items-center">
          <RadarArt />
        </div>
        <div className="max-w-lg">
          <h1 className="text-3xl font-semibold tracking-tight">{t("onboarding.setupTitle")}</h1>
          <p className="mt-2 text-muted">{t("onboarding.setupLead")}</p>
        </div>
      </div>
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

export default function Login({ setup }: { setup: boolean }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<"form" | "demo" | null>(null);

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

  return (
    <AuthLayout>
      <h2 className="text-xl font-semibold tracking-tight">{t(setup ? "onboarding.createOwner" : "onboarding.signIn")}</h2>
      {setup && <p className="mt-1 text-muted">{t("onboarding.createOwnerHelp")}</p>}
      <form
        className="mt-6 grid gap-4"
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
      {setup && (
        <>
          <div className="my-5 flex items-center gap-3 text-[13px] text-faint before:h-px before:flex-1 before:bg-line after:h-px after:flex-1 after:bg-line">
            {t("onboarding.or")}
          </div>
          <Button className="w-full" busy={busy === "demo"} onClick={() => void demo()}>
            {t("onboarding.tryDemo")}
          </Button>
          <p className="mt-2 flex items-center justify-center gap-1.5 text-[13px] text-muted">
            <ShieldCheck className="size-3.5" aria-hidden />
            {t("onboarding.tryDemoHelp")}
          </p>
        </>
      )}
    </AuthLayout>
  );
}
