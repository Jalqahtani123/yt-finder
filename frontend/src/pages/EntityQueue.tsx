import { useQuery } from "@tanstack/react-query";
import { Send } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { EntityCard, KindTile, placeLine } from "../components/EntityCard";
import { ReviewQueue, type Status } from "../components/ReviewQueue";
import { Button, Select } from "../components/ui";
import { api } from "../lib/api";
import { humanize, REASON_CHOICES, useFields } from "../lib/entities";
import { region } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { useDraft } from "../lib/review";
import type { Entity, EntityKind } from "../lib/types";

const SORTS = ["score", "newest", "title"] as const;

function Filters({ type, status, value, onChange }: { type: EntityKind; status: Status; value: string; onChange: (next: string) => void }) {
  const fields = useFields(type);
  const { data = {} } = useQuery({ queryKey: ["entities", "facets", type, status], queryFn: () => api.get<Record<string, { value: string; count: number }[]>>(`/entities/facets?type=${type}&status=${status}`) });
  const label = (name: string) => (name in { city: 1, country: 1, source: 1 } ? tCode("entities.filter", name) : (fields.find((field) => `attr.${field.key}` === name)?.label ?? humanize(name)).toLowerCase());
  const [name, ...rest] = value.split("=");
  return (
    <>
      {Object.entries(data).map(([key, options]) => (
        <Select key={key} className="w-40 max-sm:w-[calc(50%-0.25rem)]" aria-label={label(key)} value={name === key ? rest.join("=") : ""} onChange={(event) => onChange(event.target.value ? `${key}=${event.target.value}` : "")}>
          <option value="">{t("entities.filter.all", { name: label(key) })}</option>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {key === "country" ? region(option.value) : key === "city" ? option.value : humanize(option.value)} ({option.count})
            </option>
          ))}
        </Select>
      ))}
    </>
  );
}

const filterQuery = (filter: string) => {
  const [name, ...rest] = filter.split("=");
  const value = encodeURIComponent(rest.join("="));
  if (!name) return "";
  return name.startsWith("attr.") ? `&attribute=${name.slice(5)}&value=${value}` : `&${name}=${value}`;
};

export function EntityQueue({ type }: { type: EntityKind }) {
  const navigate = useNavigate();
  const draft = useDraft();
  const [filter, setFilter] = useState("");
  return (
    <ReviewQueue<Entity>
      path="entities"
      param="entity"
      type={type}
      texts="entities"
      sorts={SORTS.map((id) => ({ id, label: t(`entities.sort.${id}`) }))}
      sortClass="w-32 max-sm:w-[calc(50%-0.25rem)]"
      filter={filterQuery(filter)}
      filters={(status) => <Filters type={type} status={status} value={filter} onChange={setFilter} />}
      onTab={() => setFilter("")}
      reasons={REASON_CHOICES}
      subject={(entity) => [entity.ref, entity.entity_type]}
      rail={(entity) => ({ icon: <KindTile type={entity.entity_type} />, note: [entity.subtitle, placeLine(entity)].filter(Boolean).join(" · ") })}
      card={(entity, actions) => <EntityCard entity={entity} actions={actions} />}
      approvedAction={(entity) => (
        <Button variant="primary" icon={<Send className="size-4" />} busy={draft.isPending} onClick={() => (entity.contact_id ? void navigate(`/outreach?creator=${entity.contact_id}`) : draft.mutate(entity))}>
          {t(entity.contact_id ? "entities.openOutreach" : "entities.outreach")}
        </Button>
      )}
    />
  );
}
