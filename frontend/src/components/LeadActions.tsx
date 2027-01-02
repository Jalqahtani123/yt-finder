import { AppWindow, Check, ExternalLink, Send, Star, Undo2, X } from "lucide-react";
import { useNavigate } from "react-router";
import { usePhone } from "../hooks/useMedia";
import { t } from "../lib/i18n";
import { isEntity, refOf, type Lead } from "../lib/lead";
import type { Action } from "../lib/review";
import { useCan } from "../lib/session";
import { isSnoozed, type Preset } from "../lib/snooze";
import type { Creator } from "../lib/types";
import { MoreMenu, type MenuItem } from "./MoreMenu";
import { usePluginItems } from "./PluginActions";
import { Button, IconButton, ShortcutHint } from "./ui";
import type { Writer } from "./Writer";
import { Needs } from "./Needs";
import { SKIP_MENU, SkipMenu, WakeButton } from "./SkipMenu";

export const canDecide = (lead: { status: string }) => ["pending", "skipped", "filtered"].includes(lead.status);

/** Everything that can be done with one lead: decide, undo, write to it, and look closer. */
export function LeadActions({ lead, act, undo, undoing, busy, compact, hints, writer, snooze }: { lead: Lead; act: (action: Action) => void; snooze: (preset: Preset) => void; undo: () => void; undoing?: boolean; busy?: boolean; compact?: boolean; hints?: boolean; writer: Writer }) {
  const navigate = useNavigate();
  const tight = usePhone() || !!compact; // the rest goes behind one button
  const canReview = useCan("REVIEWER");
  const entity = isEntity(lead) ? lead : null;
  const plugins = usePluginItems(refOf(lead), entity?.entity_type ?? "creator");
  const written = entity ? !!entity.contact_id : !["", "approved"].includes((lead as Creator).stage);
  const open = canDecide(lead);
  const strong: MenuItem = { id: "strong", label: t("queue.strong"), icon: <Star className="size-4" />, run: () => act("strong_approve") };
  const look: MenuItem[] = [
    ...(lead.url && canReview ? [{ id: "check", label: t("queue.check"), icon: <AppWindow className="size-4" />, run: () => void navigate(`/browser?${entity ? "entity" : "creator"}=${lead.id}`) }] : []),
    ...(lead.url ? [{ id: "open", label: t(entity ? "entities.open" : "queue.openChannel"), icon: <ExternalLink className="size-4" />, run: () => window.open(lead.url, "_blank", "noopener") }] : []),
  ];
  return (
    <>
      {open && (
        <Needs role="REVIEWER">
          <Button variant="positive" className="max-md:flex-1" icon={<Check className="size-4" />} disabled={busy} onClick={() => act("approve")}>
            {t("queue.approve")} {hints && <ShortcutHint keys="A" />}
          </Button>
          <Button variant="danger" className="max-md:flex-1" icon={<X className="size-4" />} disabled={busy} onClick={() => act("reject")}>
            {t("queue.reject")} {hints && <ShortcutHint keys="R" />}
          </Button>
          {!tight && (
            <Button icon={strong.icon} disabled={busy} onClick={strong.run}>
              {strong.label}
            </Button>
          )}
          {lead.status === "pending" && !isSnoozed(lead) && <SkipMenu id={hints ? SKIP_MENU : undefined} hint={hints} busy={busy} onSnooze={snooze} onSkip={() => act("skip")} />}
          {isSnoozed(lead) && <WakeButton lead={lead} />}
        </Needs>
      )}
      {lead.status === "approved" && (canReview || written) && (
        <Button variant="primary" icon={<Send className="size-4" />} busy={writer.busy} onClick={() => writer.start(lead)}>
          {t(written ? "queue.openOutreach" : "entities.outreach")} {hints && <ShortcutHint keys="E" />}
        </Button>
      )}
      {!canDecide(lead) && (
        <Needs role="REVIEWER">
          <Button icon={<Undo2 className="size-4" />} busy={undoing} onClick={undo}>
            {t("queue.undo")}
          </Button>
        </Needs>
      )}
      <span className="ms-auto flex gap-1">
        {!tight &&
          look.map((item) => (
            <IconButton key={item.id} label={item.label} onClick={item.run}>
              {item.icon}
            </IconButton>
          ))}
        <MoreMenu up busy={plugins.busy} items={[...(tight ? [...(open && canReview ? [strong] : []), ...look] : []), ...plugins.items]} />
      </span>
      {plugins.dialog}
    </>
  );
}
