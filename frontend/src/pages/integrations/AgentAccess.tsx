import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Cable, Copy, Plus, Trash2, Wrench } from "lucide-react";
import { useId, useState } from "react";
import { CopyButton } from "../../components/CopyButton";
import { Modal } from "../../components/Dialog";
import { LoadError } from "../../components/Empty";
import { Badge, Button, Disclosure, Field, IconButton, Input, Panel, SecretInput, Skeleton, Switch } from "../../components/ui";
import { Trouble } from "../../components/Trouble";
import { api } from "../../lib/api";
import { copyText } from "../../lib/copy";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { toast, toastError } from "../../lib/toast";
import type { MCPOverview, MCPServerItem, MCPTool } from "../../lib/types";
import { useChange } from "../../lib/useChange";

function CopyField({ label, value }: { label: string; value: string }) {
  return (
    <Field label={label}>
      {(id) => (
        <div className="flex gap-2">
          <Input id={id} readOnly value={value} className="font-mono text-xs" onFocus={(event) => event.target.select()} />
          <Button icon={<Copy className="size-4" />} onClick={() => void copyText(value)}>
            {t("common.copy")}
          </Button>
        </div>
      )}
    </Field>
  );
}

/** Something to paste elsewhere, as it is, in a block that is easy to read. */
function CopyBlock({ label, value, note }: { label: string; value: string; note?: string }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="grid gap-1.5">
      <div className="flex min-h-9 items-center justify-between gap-3">
        <h3 id={id} className="text-sm font-medium">
          {label}
        </h3>
        <CopyButton size="sm" text={value} label={t("common.copy")} />
      </div>
      <code className="block rounded-md border border-line bg-sunken px-3.5 py-3 font-mono text-sm break-all select-all">{value}</code>
      {note && <p className="text-sm font-medium text-warning">{note}</p>}
    </section>
  );
}

function Option({ on, set, label, help }: { on: boolean; set: (next: boolean) => void; label: string; help: string }) {
  return (
    <div className="flex items-start gap-3 text-sm">
      <Switch checked={on} onChange={set} label={label} />
      <div>
        <div className="font-medium">{label}</div>
        <div className="text-ink-secondary">{help}</div>
      </div>
    </div>
  );
}

function TokenDialog({ url, onClose }: { url: string; onClose: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState("");
  const [canRun, setCanRun] = useState(true);
  const [canAct, setCanAct] = useState(false);
  const create = useMutation({
    mutationFn: () => api.post<{ token: string }>("/mcp/tokens", { name, can_run: canRun, can_act: canRun && canAct }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["mcp"] }),
    onError: toastError,
  });
  const token = create.data?.token;
  return (
    <Modal open onClose={onClose} title={t("mcp.share.create")}>
      {token ? (
        <div className="grid gap-(--card-gap)">
          <CopyBlock label={t("mcp.share.bearer")} value={token} note={t("mcp.share.made")} />
          <CopyBlock label={t("mcp.share.connect")} value={`claude mcp add --transport http scoutos ${url} --header "Authorization: Bearer ${token}"`} />
        </div>
      ) : (
        <form
          className="grid gap-(--card-gap)"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <Field label={t("mcp.share.name")}>{(id) => <Input id={id} required maxLength={60} value={name} placeholder={t("mcp.share.namePlaceholder")} onChange={(event) => setName(event.target.value)} />}</Field>
          <Option on={canRun} set={setCanRun} label={t("mcp.share.canRun")} help={t("mcp.share.canRunHelp")} />
          {canRun && <Option on={canAct} set={setCanAct} label={t("mcp.share.canAct")} help={t("mcp.share.canActHelp")} />}
          <Button type="submit" variant="primary" className="justify-self-start" busy={create.isPending} disabled={!name.trim()}>
            {t("mcp.share.create")}
          </Button>
        </form>
      )}
    </Modal>
  );
}

const ToolList = ({ tools }: { tools: MCPTool[] }) => (
  <ul className="mt-2 grid gap-2">
    {tools.map((tool) => (
      <li key={tool.name}>
        <span className="font-mono text-xs">{tool.name}</span>
        <span className="block text-ink-secondary">{tool.description}</span>
      </li>
    ))}
  </ul>
);

function Share({ data }: { data: MCPOverview }) {
  const change = useChange("mcp");
  const [creating, setCreating] = useState(false);
  return (
    <Panel
      flush
      title={t("mcp.share.title")}
      hint={t("mcp.share.help")}
      actions={
        <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setCreating(true)}>
          {t("mcp.share.create")}
        </Button>
      }
    >
      <div className="border-t border-line p-(--card-p)">
        <CopyField label={t("mcp.share.endpoint")} value={data.url} />
      </div>
      <ul>
        {data.tokens.map((token) => (
          <li key={token.id} className="flex items-center gap-3 border-t border-line py-1.5 pe-2 ps-4 text-sm">
            <span className="min-w-0 flex-1 truncate">
              <span className="font-medium">{token.name}</span> <span className="font-mono text-xs text-ink-muted">…{token.hint}</span>
            </span>
            <Badge tone={token.can_act ? "warning" : token.can_run ? "neutral" : "positive"}>{t(token.can_act ? "mcp.share.acts" : token.can_run ? "mcp.share.runs" : "mcp.share.readOnly")}</Badge>
            <span className="text-ink-muted max-sm:hidden">{token.last_used_at ? t("mcp.share.used", { when: ago(token.last_used_at) }) : t("mcp.share.never")}</span>
            <IconButton label={`${t("mcp.share.revoke")} ${token.name}`} disabled={change.isPending} onClick={() => change.mutate(() => api.delete(`/mcp/tokens/${token.id}`))}>
              <Trash2 className="size-4" />
            </IconButton>
          </li>
        ))}
        {!data.tokens.length && <li className="border-t border-line row text-ink-secondary">{t("mcp.share.none")}</li>}
      </ul>
      <Disclosure className="border-t border-line row" label={t("mcp.share.tools", { count: data.tools.length })}>
        <ToolList tools={data.tools} />
      </Disclosure>
      {creating && <TokenDialog url={data.url} onClose={() => setCreating(false)} />}
    </Panel>
  );
}

function ServerDialog({ server, onClose }: { server?: MCPServerItem; onClose: () => void }) {
  const client = useQueryClient();
  const [form, setForm] = useState({ name: server?.name ?? "", url: server?.url ?? "", header: server?.header ?? "Authorization", token: "" });
  const save = useMutation({
    mutationFn: async () => {
      const saved = server ? await api.put<MCPServerItem>(`/mcp/servers/${server.id}`, form) : await api.post<MCPServerItem>("/mcp/servers", form);
      return api.post<{ ok: boolean; message: string }>(`/mcp/servers/${saved.id}/test`);
    },
    onSuccess: (result) => {
      toast(result.message, result.ok ? "positive" : "danger");
      onClose();
    },
    onError: toastError,
    onSettled: () => client.invalidateQueries({ queryKey: ["mcp"] }),
  });
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) => setForm({ ...form, [key]: event.target.value });
  return (
    <Modal
      open
      onClose={onClose}
      title={t(server ? "mcp.servers.edit" : "mcp.servers.add")}
      footer={
        <Button type="submit" form="mcp-server" variant="primary" busy={save.isPending}>
          {t("mcp.servers.saveTest")}
        </Button>
      }
    >
      <form
        id="mcp-server"
        className="grid gap-(--card-gap)"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <Field label={t("mcp.servers.name")}>{(id) => <Input id={id} required maxLength={60} value={form.name} onChange={set("name")} />}</Field>
        <Field label={t("mcp.servers.url")} help={t("mcp.servers.urlHelp")}>
          {(id) => <Input id={id} type="url" required value={form.url} placeholder="https://example.com/mcp" onChange={set("url")} />}
        </Field>
        <div className="grid gap-(--card-gap) sm:grid-cols-[2fr_1fr]">
          <Field label={`${t("mcp.servers.token")} (${t("common.optional")})`} help={t("onboarding.keyStored")}>
            {(id) => <SecretInput id={id} name={t("mcp.servers.token")} value={form.token} placeholder={server?.token} onChange={set("token")} />}
          </Field>
          <Field label={t("mcp.servers.header")}>{(id) => <Input id={id} value={form.header} onChange={set("header")} />}</Field>
        </div>
      </form>
    </Modal>
  );
}

function ServerRow({ server, onEdit }: { server: MCPServerItem; onEdit: () => void }) {
  const change = useChange("mcp", "discover");
  const patch = (body: object) => change.mutate(() => api.patch(`/mcp/servers/${server.id}`, body));
  const allow = (name: string, on: boolean) => patch({ allowed_tools: on ? [...server.allowed_tools, name] : server.allowed_tools.filter((item) => item !== name) });
  const test = () =>
    change.mutate(async () => {
      const result = await api.post<{ ok: boolean; message: string }>(`/mcp/servers/${server.id}/test`);
      toast(result.message, result.ok ? "positive" : "danger");
    });
  return (
    <li className="grid gap-2 border-t border-line row">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Switch checked={server.enabled} disabled={change.isPending} label={server.name} onChange={(enabled) => patch({ enabled })} />
        <span className="min-w-0 flex-1 basis-40">
          <span className="block font-medium">{server.name}</span>
          <span className="block truncate text-ink-muted">{server.url}</span>
        </span>
        <Badge tone={{ connected: "positive", error: "danger", untested: "warning" }[server.status] as "positive"}>{t(`integrations.status.${server.status}`)}</Badge>
        <span className="flex">
          <Button size="sm" variant="ghost" busy={change.isPending} onClick={test}>
            {t("mcp.servers.test")}
          </Button>
          <Button size="sm" variant="ghost" onClick={onEdit}>
            {t("common.edit")}
          </Button>
          <IconButton label={`${t("common.remove")} ${server.name}`} disabled={change.isPending} onClick={() => change.mutate(() => api.delete(`/mcp/servers/${server.id}`))}>
            <Trash2 className="size-4" />
          </IconButton>
        </span>
      </div>
      {server.status === "error" && (
        <Trouble kind="mcp" name={server.name} detail={server.status_message}>
          <Button size="sm" busy={change.isPending} onClick={test}>
            {t("errors.trouble.mcp.action")}
          </Button>
        </Trouble>
      )}
      {server.tools.length ? (
        <ul className="grid gap-2 rounded-md bg-sunken/60 p-3">
          {server.tools.map((tool) => (
            <li key={tool.name} className="flex items-start gap-3">
              <Switch checked={server.allowed_tools.includes(tool.name)} disabled={change.isPending} label={t("mcp.servers.allow", { name: tool.title })} onChange={(on) => allow(tool.name, on)} />
              <span className="min-w-0 flex-1">
                <span className="font-medium">{tool.title}</span> <Badge tone={tool.read_only ? "positive" : "warning"}>{t(tool.read_only ? "mcp.servers.readOnly" : "mcp.servers.mayChange")}</Badge>
                <span className="line-clamp-2 text-ink-secondary">{tool.description}</span>
              </span>
            </li>
          ))}
        </ul>
      ) : (
        server.status === "untested" && <p className="text-ink-secondary">{t("mcp.servers.untested")}</p>
      )}
    </li>
  );
}

function Servers({ data }: { data: MCPOverview }) {
  const [editing, setEditing] = useState<MCPServerItem | "new" | null>(null);
  return (
    <Panel
      flush
      title={t("mcp.servers.title")}
      hint={t("mcp.servers.help")}
      actions={
        <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setEditing("new")}>
          {t("mcp.servers.add")}
        </Button>
      }
    >
      <ul>
        {data.servers.map((server) => (
          <ServerRow key={server.id} server={server} onEdit={() => setEditing(server)} />
        ))}
        {!data.servers.length && (
          <li className="flex items-center gap-2 border-t border-line row text-ink-secondary">
            <Wrench className="size-4" aria-hidden /> {t("mcp.servers.none")}
          </li>
        )}
      </ul>
      {data.dry_run && data.servers.some((server) => server.tools.some((tool) => !tool.read_only)) && <p className="border-t border-line bg-warning-soft row">{t("mcp.servers.dryRun")}</p>}
      {editing && <ServerDialog server={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
    </Panel>
  );
}

export function AgentAccess() {
  const { data, error, refetch } = useQuery({ queryKey: ["mcp"], queryFn: () => api.get<MCPOverview>("/mcp") });
  return (
    <section id="agents" aria-labelledby="category-agents">
      <header className="mb-3 flex items-center gap-2.5">
        <Cable className="size-4 text-ink-muted" aria-hidden />
        <h2 id="category-agents" className="font-semibold">
          {t("mcp.title")}
        </h2>
        <span className="text-sm text-ink-secondary max-sm:hidden">{t("mcp.hint")}</span>
      </header>
      {error && !data ? (
        <LoadError error={error} retry={() => void refetch()} />
      ) : !data ? (
        <Skeleton className="h-48" />
      ) : (
        <div className="grid items-start gap-(--card-gap) lg:grid-cols-2">
          <Share data={data} />
          <Servers data={data} />
        </div>
      )}
    </section>
  );
}
