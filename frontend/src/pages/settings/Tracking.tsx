import { useQuery } from "@tanstack/react-query";
import { Copy, Eye, EyeOff, RefreshCw } from "lucide-react";
import { useState } from "react";
import { LoadError } from "../../components/Empty";
import { Button, IconButton, PageSkeleton, Panel } from "../../components/ui";
import { api } from "../../lib/api";
import { copyText } from "../../lib/copy";
import { t } from "../../lib/i18n";
import { useWorkspace } from "../../lib/session";
import { useChange } from "../../lib/useChange";

export function Tracking() {
  const workspace = useWorkspace();
  const change = useChange("telemetry");
  const [visible, setVisible] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const { data, error, refetch } = useQuery({ queryKey: ["telemetry"], queryFn: () => api.get<{ key: string; url: string }>("/telemetry/key") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const masked = `${data.key.slice(0, 5)}${"•".repeat(20)}`;
  const example = (key: string) => `curl -X POST ${data.url} \\
  -H "X-ScoutOS-Key: ${key}" \\
  -H "Content-Type: application/json" \\
  -d '{"event": "signup", "code": "CREATOR", "user_id": "42"}'`;
  return (
    <>
      <Panel title={t("settings.tracking.title")} hint={workspace?.tracking_hint}>
        <dl className="grid gap-3 text-sm">
          {([["address", data.url, data.url], ["key", visible ? data.key : masked, data.key]] as const).map(([label, shown, value]) => (
            <div key={label} className="min-w-0">
              <dt className="mb-1 font-medium">{t(`settings.tracking.${label}`)}</dt>
              <dd className="flex items-center gap-1 rounded-md border border-line bg-sunken pe-1 ps-3">
                <code className="min-w-0 flex-1 truncate font-mono text-xs">{shown}</code>
                {label === "key" && <IconButton label={t(visible ? "settings.tracking.hide" : "settings.tracking.show")} onClick={() => setVisible(!visible)}>{visible ? <EyeOff className="size-4" /> : <Eye className="size-4" />}</IconButton>}
                <IconButton label={`${t("common.copy")}: ${t(`settings.tracking.${label}`)}`} onClick={() => void copyText(value)}><Copy className="size-4" /></IconButton>
              </dd>
            </div>
          ))}
        </dl>
        <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
          {confirm ? (
            <>
              <span>{t("settings.tracking.confirm")}</span>
              <Button size="sm" variant="danger" busy={change.isPending} onClick={() => change.mutate(() => api.post("/telemetry/key"), { onSuccess: () => setConfirm(false) })}>{t("settings.tracking.rotate")}</Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(false)}>{t("common.cancel")}</Button>
            </>
          ) : (
            <Button size="sm" icon={<RefreshCw className="size-3.5" />} onClick={() => setConfirm(true)}>{t("settings.tracking.rotate")}</Button>
          )}
        </div>
      </Panel>
      <Panel title={t("settings.tracking.example")} actions={<Button size="sm" icon={<Copy className="size-3.5" />} onClick={() => void copyText(example(data.key))}>{t("common.copy")}</Button>}>
        <pre tabIndex={0} role="region" aria-label={t("settings.tracking.example")} className="scroll-slim overflow-x-auto rounded-md bg-sunken p-3 font-mono text-xs leading-relaxed">{example(visible ? data.key : masked)}</pre>
        <table className="mt-4 w-full table-fixed text-sm">
          <tbody>
            {(["signup", "retained_d1", "retained_d7", "revenue"] as const).map((event) => (
              <tr key={event} className="border-t border-line align-top">
                <th className="w-28 py-2 pe-3 [overflow-wrap:anywhere] sm:w-32  text-start font-mono text-xs leading-5 font-normal">{event}</th>
                <td className="py-2">
                  {workspace?.events[event]} <span className="block text-ink-secondary">{t(`settings.tracking.events.${event}`)}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-3 text-sm text-ink-secondary">{t("settings.tracking.privacy")}</p>
      </Panel>
    </>
  );
}
