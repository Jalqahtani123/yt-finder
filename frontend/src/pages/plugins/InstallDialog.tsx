import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileUp, ShieldAlert } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Permissions } from "../../components/Permissions";
import { Modal } from "../../components/Dialog";
import { Badge, Button, Field, Input, Tabs } from "../../components/ui";
import { api } from "../../lib/api";
import { t } from "../../lib/i18n";
import { toast, toastError } from "../../lib/toast";
import type { PluginPreview } from "../../lib/types";

type Source = "git" | "zip" | "registry" | "folder";
interface Entry {
  id: string;
  name: string;
  description: string;
  version: string;
  author: string;
  git: string;
  ref: string;
  zip: string;
  sha256: string;
}

function Review({ preview, onBack, onDone }: { preview: PluginPreview; onBack: () => void; onDone: () => void }) {
  const client = useQueryClient();
  const { manifest } = preview;
  const install = useMutation({
    mutationFn: () => api.post<{ name: string }>("/plugins/install", { token: preview.token }),
    onSuccess: ({ name }) => {
      toast(t("plugins.installer.installed", { name }));
      for (const key of ["plugins", "entities"]) void client.invalidateQueries({ queryKey: [key] });
      onDone();
    },
    onError: toastError,
  });
  return (
    <div className="grid gap-5">
      <header>
        <h3 className="text-lg font-semibold">
          {manifest.name} <span className="font-normal text-ink-muted">{manifest.version}</span>
        </h3>
        <p className="text-ink-secondary">{manifest.description}</p>
        <p className="mt-1.5 flex flex-wrap gap-1.5">
          <Badge>{t(`plugins.categories.${manifest.category}`)}</Badge>
          {manifest.license && <Badge>{manifest.license}</Badge>}
          <Badge>{t("plugins.installer.files", { count: preview.files })}</Badge>
        </p>
      </header>
      <section>
        <h4 className="mb-2.5 text-sm font-semibold">{t("plugins.installer.wants")}</h4>
        {manifest.permissions.length ? <Permissions plugin={manifest} explain fresh={preview.new_permissions} /> : <p className="text-sm text-ink-secondary">{t("plugins.installer.wantsNothing")}</p>}
      </section>
      <p className="flex gap-2.5 rounded-md bg-warning-soft px-3 py-2.5 text-sm">
        <ShieldAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
        {t("plugins.installer.trust", { author: manifest.author || t("plugins.installer.unknownAuthor") })}
      </p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm text-ink-secondary">
        <dt>{t("plugins.source")}</dt>
        <dd className="break-all">{preview.source}</dd>
        <dt>{t("plugins.checksum")}</dt>
        <dd className="font-mono text-xs leading-5 break-all">{preview.checksum}</dd>
      </dl>
      <div className="flex justify-end gap-2">
        <Button onClick={onBack}>{t("common.back")}</Button>
        <Button variant="primary" busy={install.isPending} onClick={() => install.mutate()}>
          {preview.replaces ? t("plugins.installer.update", { version: preview.replaces }) : t("plugins.installer.confirm")}
        </Button>
      </div>
    </div>
  );
}

const Row = ({ children, onSubmit }: { children: ReactNode; onSubmit: () => void }) => (
  <form
    className="grid gap-(--card-gap)"
    onSubmit={(event) => {
      event.preventDefault();
      onSubmit();
    }}
  >
    {children}
  </form>
);

export function InstallDialog({ onClose }: { onClose: () => void }) {
  const [source, setSource] = useState<Source>("git");
  const [location, setLocation] = useState("");
  const [ref, setRef] = useState("");
  const [registry, setRegistry] = useState<Entry[] | null>(null);
  const [preview, setPreview] = useState<PluginPreview | null>(null);
  const check = useMutation({ mutationFn: (load: () => Promise<PluginPreview>) => load(), onSuccess: setPreview, onError: toastError });
  const browse = useMutation({ mutationFn: () => api.get<{ plugins: Entry[] }>(`/plugins/registry?url=${encodeURIComponent(location)}`), onSuccess: ({ plugins }) => setRegistry(plugins), onError: toastError });
  const inspect = (body: { kind: "git" | "zip" | "folder"; location: string; ref?: string; sha256?: string }) => check.mutate(() => api.post<PluginPreview>("/plugins/inspect", body));

  const checkButton = (
    <Button type="submit" variant="primary" className="justify-self-start" busy={check.isPending} disabled={!location.trim()}>
      {t("plugins.installer.check")}
    </Button>
  );
  const forms: Record<Source, ReactNode> = {
    git: (
      <Row onSubmit={() => inspect({ kind: "git", location, ref })}>
        <Field label={t("plugins.installer.gitUrl")} help={t("plugins.installer.gitHelp")}>
          {(id) => <Input id={id} type="url" required value={location} placeholder="https://github.com/owner/plugin" onChange={(event) => setLocation(event.target.value)} />}
        </Field>
        <Field label={`${t("plugins.installer.ref")} (${t("common.optional")})`}>{(id) => <Input id={id} value={ref} placeholder="v1.0.0" onChange={(event) => setRef(event.target.value)} />}</Field>
        {checkButton}
      </Row>
    ),
    zip: (
      <div className="grid gap-2">
        <label className="flex h-28 cursor-pointer flex-col items-center justify-center gap-2 rounded-md border border-dashed border-line-strong text-ink-secondary transition-colors focus-within:outline-2 focus-within:outline-accent hover:border-ink-muted hover:text-ink">
          <FileUp className="size-5" aria-hidden />
          {check.isPending ? t("plugins.working") : t("plugins.installer.zipFile")}
          <input
            type="file"
            accept=".zip,application/zip"
            className="sr-only"
            disabled={check.isPending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) check.mutate(() => api.upload<PluginPreview>("/plugins/upload", file));
              event.target.value = "";
            }}
          />
        </label>
        <p className="text-sm text-ink-secondary">{t("plugins.installer.zipHelp")}</p>
      </div>
    ),
    registry: (
      <div className="grid gap-(--card-gap)">
        <Row onSubmit={() => browse.mutate()}>
          <Field label={t("plugins.installer.registryUrl")} help={t("plugins.installer.registryHelp")}>
            {(id) => <Input id={id} type="url" required value={location} placeholder="https://example.com/registry.json" onChange={(event) => setLocation(event.target.value)} />}
          </Field>
          <Button type="submit" className="justify-self-start" busy={browse.isPending} disabled={!location.trim()}>
            {t("plugins.installer.browse")}
          </Button>
        </Row>
        {registry && (
          <ul className="rounded-md border border-line [&>li:first-child]:border-0">
            {registry.map((entry) => (
              <li key={entry.id} className="flex items-center gap-3 border-t border-line px-3 py-2.5">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">
                    {entry.name} <span className="font-normal text-ink-muted">{entry.version}</span>
                  </span>
                  <span className="block text-sm text-ink-secondary">{entry.description}</span>
                </span>
                <Button size="sm" disabled={check.isPending || !(entry.git || entry.zip)} onClick={() => inspect(entry.git ? { kind: "git", location: entry.git, ref: entry.ref } : { kind: "zip", location: entry.zip, sha256: entry.sha256 })}>
                  {t("plugins.installer.confirm")}
                </Button>
              </li>
            ))}
            {!registry.length && <li className="px-3 py-4 text-center text-sm text-ink-secondary">{t("plugins.installer.emptyRegistry")}</li>}
          </ul>
        )}
      </div>
    ),
    folder: (
      <Row onSubmit={() => inspect({ kind: "folder", location })}>
        <Field label={t("plugins.installer.folder")} help={t("plugins.installer.folderHelp")}>
          {(id) => <Input id={id} required value={location} placeholder="/data/my-plugin" onChange={(event) => setLocation(event.target.value)} />}
        </Field>
        {checkButton}
      </Row>
    ),
  };
  return (
    <Modal open onClose={onClose} title={t(preview ? "plugins.installer.review" : "plugins.installer.title")}>
      {preview ? (
        <Review preview={preview} onBack={() => setPreview(null)} onDone={onClose} />
      ) : (
        <div className="grid gap-5">
          <Tabs
            label={t("plugins.installer.tabs.label")}
            value={source}
            onChange={(next) => {
              setSource(next);
              setLocation("");
              setRegistry(null);
            }}
            items={(["git", "zip", "registry", "folder"] as const).map((id) => ({ id, label: t(`plugins.installer.tabs.${id}`) }))}
          />
          {forms[source]}
        </div>
      )}
    </Modal>
  );
}
