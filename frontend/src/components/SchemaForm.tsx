import { FileUp } from "lucide-react";
import { useState, type ReactNode } from "react";
import { humanize } from "../lib/entities";
import { t } from "../lib/i18n";
import { toast } from "../lib/toast";
import type { FormField, FormSchema } from "../lib/types";
import { Field, Input, SecretInput, Select, Switch, Textarea } from "./ui";

type Values = Record<string, unknown>;
const isSecret = (field: FormField) => !!field.secret || field.format === "password";
const MAX_FILE = 3_000_000;

/** What the server expects: numbers as numbers, lists as lists, and nothing for fields left empty. */
function typed(schema: FormSchema, values: Values): Values {
  const result: Values = {};
  for (const [key, field] of Object.entries(schema.properties)) {
    const value = values[key];
    if (value === undefined || value === "") continue;
    if (field.type === "number" || field.type === "integer") result[key] = Number(value);
    else if (field.type === "array") result[key] = String(value).split(/[\n,]/).map((part) => part.trim()).filter(Boolean);
    else result[key] = value;
  }
  return result;
}

function FileField({ id, field, required, onText }: { id: string; field: FormField; required: boolean; onText: (text: string) => void }) {
  const [name, setName] = useState("");
  return (
    <label htmlFor={id} className="flex h-20 cursor-pointer items-center justify-center gap-2.5 rounded-md border border-dashed border-line-strong bg-surface px-3 text-sm text-ink-secondary transition-colors focus-within:outline-2 focus-within:outline-accent hover:border-ink-muted hover:text-ink">
      <FileUp className="size-4 shrink-0" aria-hidden />
      <span className="truncate">{name || t("plugins.form.chooseFile")}</span>
      <input
        id={id}
        type="file"
        required={required}
        accept={field.contentMediaType === "text/csv" ? ".csv,.tsv,.txt,text/csv" : undefined}
        className="sr-only"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (!file) return;
          if (file.size > MAX_FILE) return toast(t("plugins.form.tooLarge"), "danger");
          setName(file.name);
          void file.text().then(onText);
        }}
      />
    </label>
  );
}

/** A form built from a plugin's JSON Schema. Plugins never ship interface code. */
export function SchemaForm({ id, schema, initial = {}, saved = {}, hidden = [], onSubmit, children }: { id: string; schema: FormSchema; initial?: Values; saved?: Values; hidden?: string[]; onSubmit: (values: Values) => void; children?: ReactNode }) {
  const fields = Object.entries(schema.properties).filter(([key]) => !hidden.includes(key));
  const [values, setValues] = useState<Values>(() =>
    Object.fromEntries(
      Object.entries(schema.properties).map(([key, field]) => {
        const start = initial[key] ?? (isSecret(field) ? undefined : saved[key]) ?? field.default ?? (field.type === "boolean" ? false : "");
        return [key, Array.isArray(start) ? start.join("\n") : start];
      }),
    ),
  );
  const some = fields.some(([key]) => schema.required?.includes(key)); // only worth saying where others are not
  const set = (key: string, value: unknown) => setValues((old) => ({ ...old, [key]: value }));
  const control = (key: string, field: FormField, inputId: string, label: string) => {
    const required = !!schema.required?.includes(key);
    const text = String(values[key] ?? "");
    const example = field.examples?.[0] ? String(field.examples[0]) : undefined;
    if (field.format === "file") return <FileField id={inputId} field={field} required={required} onText={(content) => set(key, content)} />;
    if (field.enum)
      return (
        <Select id={inputId} required={required} value={text} onChange={(event) => set(key, event.target.value)}>
          {!required && field.default === undefined && <option value="">{t("plugins.form.any")}</option>}
          {field.enum.map((option) => (
            <option key={option} value={option}>
              {humanize(option)}
            </option>
          ))}
        </Select>
      );
    if (field.type === "array" || (field.maxLength ?? 0) > 500) return <Textarea id={inputId} rows={4} required={required} value={text} placeholder={example} onChange={(event) => set(key, event.target.value)} />;
    const number = field.type === "number" || field.type === "integer";
    const masked = isSecret(field) && saved[key] ? String(saved[key]) : undefined;
    if (isSecret(field)) return <SecretInput id={inputId} name={label} maxLength={field.maxLength} required={required && !masked} placeholder={masked ?? example} value={text} onChange={(event) => set(key, event.target.value)} />;
    return (
      <Input
        id={inputId}
        type={number ? "number" : field.format === "uri" ? "url" : "text"}
        step={field.type === "integer" ? 1 : number ? "any" : undefined}
        min={field.minimum}
        max={field.maximum}
        maxLength={field.maxLength}
        autoComplete="off"
        spellCheck={false}
        required={required}
        placeholder={example}
        value={text}
        onChange={(event) => set(key, event.target.value)}
      />
    );
  };
  return (
    <form
      id={id}
      className="grid gap-(--card-gap)"
      onSubmit={(event) => {
        event.preventDefault();
        event.stopPropagation();
        onSubmit(typed(schema, values));
      }}
    >
      {fields.map(([key, field]) => {
        const label = field.title ?? humanize(key);
        if (field.type === "boolean")
          return (
            <div key={key} className="flex items-start justify-between gap-4 text-sm">
              <div className="grid gap-0.5">
                <span className="font-medium">{label}</span>
                {field.description && <span className="text-ink-secondary">{field.description}</span>}
              </div>
              <Switch checked={!!values[key]} label={label} onChange={(on) => set(key, on)} />
            </div>
          );
        return (
          <Field key={key} label={some && !schema.required?.includes(key) ? `${label} (${t("common.optional")})` : label} help={field.description}>
            {(inputId) => control(key, field, inputId, label)}
          </Field>
        );
      })}
      {children}
    </form>
  );
}
