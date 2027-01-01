import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Modal } from "../../components/Dialog";
import { Button, Field, Input, Select, Textarea } from "../../components/ui";
import { api } from "../../lib/api";
import { fromLocalInput, toLocalInput } from "../../lib/copy";
import { t } from "../../lib/i18n";
import type { Campaign, Promo, VideoFormat } from "../../lib/types";
import { useChange } from "../../lib/useChange";
import { FORMATS } from "./formats";

interface Values {
  price: string;
  format: VideoFormat;
  drop_at: string;
  tracking_code: string;
  tracking_url: string;
  campaign_id: string;
  notes: string;
}

function PromoForm({ title, initial, notes, busy, onSave, onClose }: { title: string; initial: Values; notes?: boolean; busy: boolean; onSave: (body: Record<string, unknown>) => void; onClose: () => void }) {
  const [form, setForm] = useState(initial);
  const { data: campaigns } = useQuery({ queryKey: ["campaigns"], queryFn: () => api.get<Campaign[]>("/campaigns") });
  const bind = (key: keyof Values) => ({ value: form[key], onChange: (e: { target: { value: string } }) => setForm({ ...form, [key]: e.target.value }) });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const { notes: text, ...rest } = form;
    onSave({ ...rest, price: Number(form.price || 0), drop_at: fromLocalInput(form.drop_at), campaign_id: Number(form.campaign_id) || null, ...(notes && { notes: text }) });
  };
  return (
    <Modal open wide onClose={onClose} title={title} footer={<Button type="submit" form="promo" variant="primary" busy={busy}>{t("outreach.promos.save")}</Button>}>
      <form id="promo" onSubmit={submit} className="grid gap-(--card-gap) sm:grid-cols-2">
        <Field label={t("outreach.promos.price")}>{(id) => <Input id={id} type="number" min={0} step="any" {...bind("price")} />}</Field>
        <Field label={t("outreach.promos.format")}>
          {(id) => (
            <Select id={id} {...bind("format")}>
              {FORMATS.map((format) => (
                <option key={format} value={format}>
                  {t(`outreach.formats.${format}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("outreach.promos.dropAt")}>{(id) => <Input id={id} type="datetime-local" {...bind("drop_at")} />}</Field>
        <Field label={t("outreach.promos.campaign")}>
          {(id) => (
            <Select id={id} {...bind("campaign_id")}>
              <option value="">{t("outreach.promos.noCampaign")}</option>
              {campaigns?.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("outreach.promos.code")} help={notes ? undefined : t("outreach.promos.codeHelp")}>{(id) => <Input id={id} maxLength={40} className="font-mono uppercase" {...bind("tracking_code")} />}</Field>
        <Field label={t("outreach.promos.url")} help={notes ? undefined : t("outreach.promos.urlHelp")}>{(id) => <Input id={id} type="url" maxLength={400} {...bind("tracking_url")} />}</Field>
        {notes && (
          <div className="sm:col-span-2">
            <Field label={t("outreach.promos.notes")}>{(id) => <Textarea id={id} maxLength={2000} {...bind("notes")} />}</Field>
          </div>
        )}
      </form>
    </Modal>
  );
}

export function BookDialog({ creator, suggested, onClose }: { creator: { id: number; title: string; recommended_format: string }; suggested: number | null; onClose: () => void }) {
  const change = useChange("outreach", "promos", "campaigns");
  const initial: Values = { price: String(suggested ?? ""), format: (creator.recommended_format || "integration") as VideoFormat, drop_at: "", tracking_code: "", tracking_url: "", campaign_id: "", notes: "" };
  return (
    <PromoForm
      title={t("outreach.promos.book", { name: creator.title })}
      initial={initial}
      busy={change.isPending}
      onSave={(body) => change.mutate(() => api.post("/promos", { ...body, creator_id: creator.id }), { onSuccess: onClose })}
      onClose={onClose}
    />
  );
}

export function EditPromo({ promo, onClose }: { promo: Promo; onClose: () => void }) {
  const change = useChange("promos", "campaigns", "outreach");
  const initial: Values = {
    price: String(promo.price),
    format: promo.format,
    drop_at: toLocalInput(promo.drop_at),
    tracking_code: promo.tracking_code,
    tracking_url: promo.tracking_url,
    campaign_id: String(promo.campaign_id ?? ""),
    notes: promo.notes,
  };
  return <PromoForm notes title={t("outreach.promos.edit")} initial={initial} busy={change.isPending} onSave={(body) => change.mutate(() => api.patch(`/promos/${promo.id}`, body), { onSuccess: onClose })} onClose={onClose} />;
}

export function LiveDialog({ promo, onClose }: { promo: Promo; onClose: () => void }) {
  const change = useChange("promos");
  const [url, setUrl] = useState("");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => api.post(`/promos/${promo.id}/live`, { url }), { onSuccess: onClose });
  };
  return (
    <Modal open onClose={onClose} title={t("outreach.promos.liveTitle")} footer={<Button type="submit" form="live" variant="primary" busy={change.isPending}>{t("outreach.promos.liveSave")}</Button>}>
      <form id="live" onSubmit={submit}>
        <Field label={t("outreach.promos.liveUrl")} help={t("outreach.promos.liveHelp")}>{(id) => <Input id={id} required placeholder="https://youtu.be/…" value={url} onChange={(e) => setUrl(e.target.value)} />}</Field>
      </form>
    </Modal>
  );
}
