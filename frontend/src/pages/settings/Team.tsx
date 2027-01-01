import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { DataTable } from "../../components/DataTable";
import { Modal } from "../../components/Dialog";
import { LoadError } from "../../components/Empty";
import { Badge, Button, Field, Input, PageSkeleton, Panel, Select } from "../../components/ui";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useAuth } from "../../lib/session";
import type { Role, User } from "../../lib/types";
import { useChange } from "../../lib/useChange";

const ROLES: Role[] = ["ADMIN", "REVIEWER", "READ_ONLY"];

function RoleSelect({ id, value, onChange, label }: { id?: string; value: Role; onChange: (role: Role) => void; label?: string }) {
  return (
    <Select id={id} aria-label={label} value={value} onChange={(e) => onChange(e.target.value as Role)}>
      {ROLES.map((role) => (
        <option key={role} value={role}>
          {t(`settings.team.roles.${role}`)}
        </option>
      ))}
    </Select>
  );
}

function AddUser({ onClose }: { onClose: () => void }) {
  const change = useChange("users");
  const [form, setForm] = useState({ username: "", password: "", role: "REVIEWER" as Role });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => api.post("/auth/users", form), { onSuccess: onClose });
  };
  return (
    <Modal open onClose={onClose} title={t("settings.team.add")} footer={<Button type="submit" form="user" variant="primary" busy={change.isPending}>{t("settings.team.add")}</Button>}>
      <form id="user" onSubmit={submit} className="grid gap-(--card-gap)">
        <Field label={t("settings.team.username")}>{(id) => <Input id={id} required autoComplete="off" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />}</Field>
        <Field label={t("settings.team.password")} help={t("settings.team.passwordHelp")}>{(id) => <Input id={id} type="password" required minLength={10} autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />}</Field>
        <Field label={t("settings.team.role")} help={t(`settings.team.roleHelp.${form.role}`)}>{(id) => <RoleSelect id={id} value={form.role} onChange={(role) => setForm({ ...form, role })} />}</Field>
      </form>
    </Modal>
  );
}

function Password() {
  const change = useChange("auth");
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const [done, setDone] = useState(false);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => api.post("/auth/password", form), {
      onSuccess: () => {
        setForm({ current_password: "", new_password: "" });
        setDone(true);
      },
    });
  };
  return (
    <Panel title={t("settings.team.changePassword")} hint={t("settings.team.changeHint")}>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <div className="min-w-44 flex-1"><Field label={t("settings.team.current")}>{(id) => <Input id={id} type="password" required autoComplete="current-password" value={form.current_password} onChange={(e) => setForm({ ...form, current_password: e.target.value })} />}</Field></div>
        <div className="min-w-44 flex-1"><Field label={t("settings.team.new")}>{(id) => <Input id={id} type="password" required minLength={10} autoComplete="new-password" value={form.new_password} onChange={(e) => setForm({ ...form, new_password: e.target.value })} />}</Field></div>
        <Button type="submit" busy={change.isPending}>{t("common.save")}</Button>
      </form>
      {done && <p role="status" className="mt-2 text-sm text-positive">{t("settings.team.changed")}</p>}
    </Panel>
  );
}

function Members({ me }: { me: User }) {
  const change = useChange("users", "auth");
  const [adding, setAdding] = useState(false);
  const { data, error, refetch } = useQuery({ queryKey: ["users"], queryFn: () => api.get<User[]>("/auth/users") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  return (
    <>
      <Panel flush title={t("settings.team.title")} hint={t("settings.team.hint")} actions={<Button size="sm" icon={<Plus className="size-4" />} onClick={() => setAdding(true)}>{t("settings.team.add")}</Button>}>
        <DataTable
          label={t("settings.team.title")}
          rows={data}
          rowKey={(user) => user.id}
          head={{
            id: "name",
            label: t("settings.team.username"),
            cell: (user) => (
              <span className="flex flex-wrap items-center gap-2">
                {user.username} {user.id === me.id && <Badge>{t("settings.team.you")}</Badge>} {!user.is_active && <Badge tone="warning">{t("settings.team.blocked")}</Badge>}
              </span>
            ),
          }}
          columns={[
            { id: "login", label: t("settings.team.login"), cell: (user) => (user.last_login_at ? ago(user.last_login_at) : t("settings.team.never")), className: "text-ink-secondary" },
            { id: "role", label: t("settings.team.role"), cell: (user) => <span className="block max-w-40"><RoleSelect label={`${t("settings.team.role")}: ${user.username}`} value={user.role} onChange={(role) => change.mutate(() => api.patch(`/auth/users/${user.id}`, { role }))} /></span> },
          ]}
          actions={(user) => (
            <Button size="sm" className="max-md:my-2 max-md:me-2" disabled={user.id === me.id} onClick={() => change.mutate(() => api.patch(`/auth/users/${user.id}`, { is_active: !user.is_active }))}>
              {t(user.is_active ? "settings.team.block" : "settings.team.unblock")}
            </Button>
          )}
        />
      </Panel>
      {adding && <AddUser onClose={() => setAdding(false)} />}
    </>
  );
}

export function Team() {
  const me = useAuth().data?.user;
  if (!me) return null;
  return (
    <>
      {me.role === "ADMIN" && <Members me={me} />}
      <Password />
    </>
  );
}
