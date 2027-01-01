import { AppWindow, Check, ExternalLink, Send, SkipForward, Star, Undo2, X } from "lucide-react";
import { useNavigate } from "react-router";
import { usePhone } from "../hooks/useMedia";
import { t } from "../lib/i18n";
import { isEntity, refOf, type Lead } from "../lib/lead";
import { useDraft, type Action } from "../lib/review";
import { useCan } from "../lib/session";
import { MoreMenu, type MenuItem } from "./MoreMenu";
import { usePluginItems } from "./PluginActions";
import { Button, IconButton } from "./ui";

export const canDecide = (lead: { status: string }) => ["pending", "skipped", "filtered"].includes(lead.status);

/** Everything that can be done with one lead: decide, undo, write to it, and look closer. */
export function LeadActions({ lead, act, undo, undoing, busy, compact }: { lead: Lead; act: (action: Action) => void; undo: () => void; undoing?: boolean; busy?: boolean; compact?: boolean }) {
  const navigate = useNavigate();
  const tight = usePhone() || !!compact; // the rest goes behind one button
  const canReview = useCan("REVIEWER");
  const draft = useDraft();
  const entity = isEntity(lead) ? lead : null;
  const plugins = usePluginItems(refOf(lead), entity?.entity_type ?? "creator");
  const contact = entity ? entity.contact_id : lead.id;
  const open = canReview && canDecide(lead);
  const strong: MenuItem = { id: "strong", label: t("queue.strong"), icon: <Star className="size-4" />, run: () => act("strong_approve") };
  const look: MenuItem[] = [
    ...(lead.url && canReview ? [{ id: "check", label: t("queue.check"), icon: <AppWindow className="size-4" />, run: () => void navigate(`/browser?${entity ? "entity" : "creator"}=${lead.id}`) }] : []),
    ...(lead.url ? [{ id: "open", label: t(entity ? "entities.open" : "queue.openChannel"), icon: <ExternalLink className="size-4" />, run: () => window.open(lead.url, "_blank", "noopener") }] : []),
  ];
  return (
    <>
      {open && (
        <>
          <Button variant="positive" className="max-md:flex-1" icon={<Check className="size-4" />} disabled={busy} onClick={() => act("approve")}>
            {t("queue.approve")}
          </Button>
          <Button variant="danger" className="max-md:flex-1" icon={<X className="size-4" />} disabled={busy} onClick={() => act("reject")}>
            {t("queue.reject")}
          </Button>
          {!tight && (
            <Button icon={strong.icon} disabled={busy} onClick={strong.run}>
              {strong.label}
            </Button>
          )}
          <Button variant="ghost" icon={<SkipForward className="size-4" />} aria-label={t("queue.skip")} disabled={busy} onClick={() => act("skip")}>
            <span className="max-md:hidden">{t("queue.skip")}</span>
          </Button>
        </>
      )}
      {lead.status === "approved" && (canReview || !!contact) && (
        <Button variant="primary" icon={<Send className="size-4" />} busy={draft.isPending} onClick={() => (contact ? void navigate(`/outreach?creator=${contact}`) : entity && draft.mutate(entity))}>
          {t(contact ? "queue.openOutreach" : "entities.outreach")}
        </Button>
      )}
      {canReview && !canDecide(lead) && (
        <Button icon={<Undo2 className="size-4" />} busy={undoing} onClick={undo}>
          {t("queue.undo")}
        </Button>
      )}
      <span className="ms-auto flex gap-1">
        {!tight &&
          look.map((item) => (
            <IconButton key={item.id} label={item.label} onClick={item.run}>
              {item.icon}
            </IconButton>
          ))}
        <MoreMenu up busy={plugins.busy} items={[...(tight ? [...(open ? [strong] : []), ...look] : []), ...plugins.items]} />
      </span>
      {plugins.dialog}
    </>
  );
}
