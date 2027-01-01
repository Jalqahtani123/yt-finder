import { CreatorCard } from "../components/CreatorCard";
import { ReviewQueue } from "../components/ReviewQueue";
import { Avatar } from "../components/ui";
import { useEntityType } from "../lib/entities";
import { compact, languageName } from "../lib/format";
import { t } from "../lib/i18n";
import type { Creator } from "../lib/types";
import { EntityQueue } from "./EntityQueue";

const SORTS = ["score", "promo", "newest", "subscribers"] as const;
const REASONS = ["WRONG_LANGUAGE", "WRONG_REGION", "LOW_QUALITY_OR_DEAD", "WRONG_NICHE", "TOO_BIG_OR_SMALL", "NO_CONTACT_INFO", "BAD_PROMO_FIT", "CUSTOM_NOTE"] as const;

const CreatorQueue = () => (
  <ReviewQueue<Creator>
    path="creators"
    param="creator"
    texts="queue"
    sorts={SORTS.map((id) => ({ id, label: t(`queue.sort.${id}`) }))}
    sortClass="w-36 max-sm:w-full"
    reasons={REASONS.map((code) => ({ code, label: t(`queue.reasons.${code}`) }))}
    subject={(creator) => [`creator:${creator.id}`, "creator"]}
    rail={(creator) => ({ icon: <Avatar name={creator.title} src={creator.avatar_url} size={32} />, note: `${compact(creator.subscribers)}, ${languageName(creator.spoken_language) || t("common.unknown")}` })}
    card={(creator, actions) => <CreatorCard creator={creator} actions={actions} />}
  />
);

export default function Queue() {
  const [type] = useEntityType();
  return type === "creator" ? <CreatorQueue /> : <EntityQueue key={type} type={type} />;
}
