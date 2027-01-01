import { NotebookText, Send } from "lucide-react";
import type { ReactNode } from "react";
import { t, tCode } from "../lib/i18n";
import { marked, type Hit } from "../lib/search";
import { KindTile } from "./EntityCard";
import { Avatar, Badge } from "./ui";

/** A text with the typed words marked, made of plain pieces. Found text never becomes markup. */
export const Marked = ({ text, typed }: { text: string; typed: string }) => marked(text, typed).map((part, index) => (part.hit ? <mark key={index}>{part.text}</mark> : <span key={index}>{part.text}</span>));

const tile = "inline-flex size-7 shrink-0 items-center justify-center rounded-md bg-sunken text-ink-secondary";
const face = (hit: Hit): ReactNode => {
  if (hit.kind === "note") return <span className={tile}><NotebookText className="size-4" aria-hidden /></span>;
  if (hit.kind === "draft") return <span className={tile}><Send className="size-4" aria-hidden /></span>;
  return hit.kind === "creator" ? <Avatar name={hit.title} size={28} /> : <KindTile type={hit.entity_type} size={28} />;
};

export const GROUPS = ["creator", "entity", "note", "draft"] as const;
export const groupName = (kind: Hit["kind"]) => t(`common.search.groups.${kind}`);

/** One result: what it is, where the words are in it, and how it stands. */
export function HitLine({ hit, typed }: { hit: Hit; typed: string }) {
  const lead = hit.kind === "creator" || hit.kind === "entity";
  return (
    <>
      {face(hit)}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-base text-ink">
          <Marked text={hit.title} typed={typed} />
        </span>
        <span className="block truncate text-xs text-ink-secondary">
          <Marked text={[hit.subtitle, hit.detail].filter(Boolean).join(" · ")} typed={typed} />
        </span>
      </span>
      {lead ? <Badge tone={hit.status === "approved" ? "positive" : hit.status === "pending" ? "warning" : "neutral"}>{tCode("queue.tabs", hit.status)}</Badge> : hit.kind === "draft" && <Badge tone="accent">{tCode("outreach.messageStatus", hit.status)}</Badge>}
    </>
  );
}
