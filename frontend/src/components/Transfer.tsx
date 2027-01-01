import { Download, LoaderCircle, TriangleAlert, Upload } from "lucide-react";
import { useRef, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import { api } from "../lib/api";
import { dateTime } from "../lib/format";
import { t } from "../lib/i18n";
import { toast, toastError } from "../lib/toast";
import type { ImportPreview } from "../lib/types";
import { Modal } from "./Dialog";
import { Button, Field, Input } from "./ui";

interface Status {
  instance: string;
  last_import: { ok: boolean; message: string; saved?: string } | null;
}
const KINDS = ["accounts", "workspaces", "creators", "results", "plugins"] as const;
const IMPORTED = "scoutos-imported";

/** After an import the page loads again. This says how it went, once. */
export function announceImport() {
  const saved = sessionStorage.getItem(IMPORTED);
  if (saved === null) return;
  sessionStorage.removeItem(IMPORTED);
  toast([t("settings.transfer.done"), saved && t("settings.transfer.saved", { name: saved })].filter(Boolean).join(" "));
}

/** Wait until ScoutOS has restarted with the imported data. */
async function restarted(before: string): Promise<Status["last_import"]> {
  const end = Date.now() + 180_000;
  while (Date.now() < end) {
    await new Promise((done) => setTimeout(done, 700));
    const now = await api.get<Status>("/transfer/status").catch(() => undefined); // not answering while it restarts
    if (now && now.instance !== before) return now.last_import;
  }
  throw new Error(t("settings.transfer.slow"));
}

export function ExportButton() {
  const [params, setParams] = useSearchParams();
  const [open, setOpen] = useState(params.has("export")); // the command palette opens it this way
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const close = () => {
    setOpen(false);
    setPassword("");
    if (params.has("export")) setParams({}, { replace: true });
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const { token, name } = await api.post<{ token: string; name: string }>("/transfer/export", { password });
      const link = Object.assign(document.createElement("a"), { href: `/api/transfer/export/${token}`, download: name });
      document.body.append(link);
      link.click();
      link.remove();
      close();
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Button icon={<Download className="size-4" />} onClick={() => setOpen(true)}>
        {t("settings.transfer.export")}
      </Button>
      <Modal
        open={open}
        onClose={close}
        title={t("settings.transfer.exportTitle")}
        footer={
          <>
            <Button onClick={close}>{t("common.cancel")}</Button>
            <Button type="submit" form="export" variant="primary" busy={busy}>
              {t("settings.transfer.prepare")}
            </Button>
          </>
        }
      >
        <form id="export" className="grid gap-(--card-gap)" onSubmit={(event) => void submit(event)}>
          <p className="flex gap-2.5 rounded-md bg-warning-soft px-3 py-2.5 text-sm">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
            {t("settings.transfer.secret")}
          </p>
          <Field label={t("settings.transfer.password")} help={t("settings.transfer.passwordHelp")}>
            {(id) => <Input id={id} type="password" required autoFocus autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} />}
          </Field>
          {busy && (
            <p role="status" className="text-sm text-ink-secondary">
              {t("settings.transfer.preparing")}
            </p>
          )}
        </form>
      </Modal>
    </>
  );
}

/** Choose a file, see what is in it, then replace everything. `fresh` is the setup page, where there is nothing to lose. */
export function ImportButton({ fresh }: { fresh?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<ImportPreview>();
  const [busy, setBusy] = useState<"check" | "apply">();
  const check = async (file?: File) => {
    if (!file) return;
    setBusy("check");
    try {
      setPreview(await api.upload<ImportPreview>("/transfer/import", file));
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(undefined);
    }
  };
  const cancel = () => {
    if (busy) return;
    setPreview(undefined);
    void api.delete("/transfer/import").catch(() => undefined);
  };
  const apply = async () => {
    if (!preview) return;
    setBusy("apply");
    try {
      const { instance, restarting, saved } = await api.post<{ instance: string; restarting: boolean; saved: string }>("/transfer/import/apply", { token: preview.token });
      if (!restarting) {
        toast(t("settings.transfer.manual"), "info");
      } else {
        const result = await restarted(instance);
        if (result && !result.ok) throw new Error(result.message);
        sessionStorage.setItem(IMPORTED, saved);
        location.assign("/");
        return; // the page stays busy until it is gone
      }
    } catch (error) {
      toastError(error);
    }
    setBusy(undefined);
    setPreview(undefined);
  };
  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".zip,application/zip"
        className="sr-only"
        tabIndex={-1}
        aria-label={t("settings.transfer.import")}
        onChange={(event) => {
          void check(event.target.files?.[0]);
          event.target.value = ""; // so that the same file can be chosen again
        }}
      />
      <Button className={fresh ? "w-full" : undefined} icon={<Upload className="size-4" />} busy={busy === "check"} onClick={() => input.current?.click()}>
        {t(busy === "check" ? "settings.transfer.checking" : "settings.transfer.import")}
      </Button>
      <Modal
        open={!!preview}
        onClose={cancel}
        title={t(fresh ? "settings.transfer.importFresh" : "settings.transfer.importTitle")}
        footer={
          <>
            <Button onClick={cancel} disabled={!!busy}>
              {t("common.cancel")}
            </Button>
            <Button variant={fresh ? "primary" : "danger"} busy={busy === "apply"} onClick={() => void apply()}>
              {t(fresh ? "settings.transfer.import" : "settings.transfer.confirm")}
            </Button>
          </>
        }
      >
        {preview && (
          <div className="grid gap-3 text-sm">
            <p>
              {t("settings.transfer.made", { when: dateTime(preview.created_at), version: preview.version })} {preview.updated && t("settings.transfer.updated")}
            </p>
            <dl className="grid grid-cols-[1fr_auto] gap-y-1 rounded-md bg-sunken px-3 py-2.5">
              {KINDS.map((kind) => (
                <div key={kind} className="contents">
                  <dt className="text-ink-secondary">{t(`settings.transfer.counts.${kind}`)}</dt>
                  <dd className="text-end font-medium tnum">{preview.counts[kind].toLocaleString()}</dd>
                </div>
              ))}
            </dl>
            {!preview.secrets_readable && <p className="text-warning">{t("settings.transfer.unreadable")}</p>}
            {!fresh && <p>{t("settings.transfer.replaces")}</p>}
            <p>{t("settings.transfer.fresh")}</p>
            <p className={preview.dry_run ? "text-ink-secondary" : "text-warning"}>{t(preview.dry_run ? "settings.transfer.dryOn" : "settings.transfer.dryOff")}</p>
            {busy === "apply" && (
              <p role="status" className="flex items-center gap-2 font-medium">
                <LoaderCircle className="size-4 animate-spin" aria-hidden /> {t("settings.transfer.restarting")}
              </p>
            )}
          </div>
        )}
      </Modal>
    </>
  );
}
