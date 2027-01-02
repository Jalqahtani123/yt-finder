import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { toast, toastError } from "../lib/toast";
import type { IntegrationItem } from "../lib/types";
import { Button, Field, Input, SecretInput, Select } from "./ui";

/** Credential form used by both the wizard and the Integrations page. */
export function IntegrationForm({ item, onTested }: { item: IntegrationItem; onTested?: (ok: boolean) => void }) {
  const client = useQueryClient();
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(item.fields.map((f) => [f.key, f.secret ? "" : (item.values[f.key] ?? f.default)])),
  );
  const [models, setModels] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    setBusy(true);
    try {
      await api.put(`/integrations/${item.id}`, { values });
      if (!item.oauth || item.signed_in_as) {
        const result = await api.post<{ ok: boolean; message: string }>(`/integrations/${item.id}/test`);
        toast(result.message, result.ok ? "positive" : "danger");
        onTested?.(result.ok);
        if (result.ok && item.category === "ai") {
          setModels(await api.get<string[]>(`/integrations/${item.id}/models`).catch(() => []));
        }
      } else {
        toast(t("common.saved"));
        onTested?.(true);
      }
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
      void client.invalidateQueries({ queryKey: ["integrations"] });
      void client.invalidateQueries({ queryKey: ["dashboard"] });
    }
  };

  return (
    <form
      className="grid gap-3.5"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      {item.fields.map((field) => (
        <Field key={field.key} label={field.required ? field.label : `${field.label} (${t("common.optional")})`} help={field.help}>
          {(id) =>
            field.type === "select" ? (
              <Select id={id} value={values[field.key]} onChange={(e) => setValues({ ...values, [field.key]: e.target.value })}>
                {field.options.map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </Select>
            ) : field.type === "password" ? (
              <SecretInput id={id} name={field.label} required={field.required && !item.values[field.key]} placeholder={item.values[field.key] || field.placeholder} value={values[field.key]} onChange={(e) => setValues({ ...values, [field.key]: e.target.value })} />
            ) : (
              <>
                <Input
                  id={id}
                  type={field.type}
                  autoComplete="off"
                  spellCheck={false}
                  list={field.key === "model" && models.length ? `${id}-models` : undefined}
                  required={field.required && !(field.secret && item.values[field.key])}
                  placeholder={field.secret && item.values[field.key] ? item.values[field.key] : field.placeholder}
                  value={values[field.key]}
                  onChange={(e) => setValues({ ...values, [field.key]: e.target.value })}
                />
                {field.key === "model" && models.length > 0 && (
                  <datalist id={`${id}-models`}>
                    {models.map((model) => (
                      <option key={model} value={model} />
                    ))}
                  </datalist>
                )}
              </>
            )
          }
        </Field>
      ))}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" variant="primary" busy={busy}>
          {item.oauth && !item.signed_in_as ? t("common.save") : t("onboarding.test")}
        </Button>
        <span className="text-sm text-ink-secondary">{t("onboarding.keyStored")}</span>
      </div>
    </form>
  );
}
