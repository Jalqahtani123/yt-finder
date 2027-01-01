import { AppWindow, FolderOpen, Globe, KeyRound, type LucideIcon } from "lucide-react";
import { t } from "../lib/i18n";
import type { PluginItem } from "../lib/types";
import { Badge } from "./ui";

const PERMISSION: Record<string, LucideIcon> = { network: Globe, browser: AppWindow, secrets: KeyRound, filesystem_readonly: FolderOpen };

function permissionHelp(plugin: Pick<PluginItem, "network_hosts">, permission: PluginItem["permissions"][number]): string {
  const hosts = plugin.network_hosts?.includes("*") ? t("plugins.permissionHelp.networkAny") : (plugin.network_hosts ?? []).join(", ");
  return t(`plugins.permissionHelp.${permission}`, { hosts });
}

export function Permissions({ plugin, explain, fresh = [] }: { plugin: PluginItem; explain?: boolean; fresh?: string[] }) {
  if (!explain)
    return (
      <ul className="flex flex-wrap gap-1.5">
        {plugin.permissions.map((permission) => {
          const Icon = PERMISSION[permission];
          return (
            <li key={permission} title={permissionHelp(plugin, permission)}>
              <Badge icon={<Icon className="size-3" aria-hidden />}>{t(`plugins.permissions.${permission}`)}</Badge>
            </li>
          );
        })}
      </ul>
    );
  return (
    <ul className="grid gap-3 text-sm">
      {plugin.permissions.map((permission) => {
        const Icon = PERMISSION[permission];
        return (
          <li key={permission} className="flex gap-2.5">
            <Icon className="mt-0.5 size-4 shrink-0 text-ink-muted" aria-hidden />
            <span className="min-w-0">
              <span className="font-medium">{t(`plugins.permissions.${permission}`)}</span> {fresh.includes(permission) && <Badge tone="warning">{t("plugins.installer.isNew")}</Badge>}
              <span className="block break-words text-ink-secondary">{permissionHelp(plugin, permission)}</span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}
