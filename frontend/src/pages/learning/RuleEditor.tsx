import { useState, type FormEvent } from "react";
import { Button, Field, Input, Select } from "../../components/ui";
import { useFields } from "../../lib/entities";
import { t } from "../../lib/i18n";
import { fieldFor, ruleFields, toPattern, toTyped, type Operator } from "../../lib/ruleFields";
import { formatRuleHuman, SOFT_POINTS } from "../../lib/rules";
import type { EntityKind, Rule } from "../../lib/types";

export interface RuleDraft {
  field: string;
  operator: string;
  pattern: string;
  effect: "skip" | "penalty";
  points: number;
}

/** A filter as plain choices, with the sentence it makes. */
export function RuleEditor({ type, rule, busy, onSave, onClose }: { type: EntityKind; rule?: Rule; busy: boolean; onSave: (draft: RuleDraft) => void; onClose: () => void }) {
  const fields = ruleFields(type, useFields(type));
  const [name, setName] = useState(rule?.field ?? "text");
  const [operator, setOperator] = useState<string>(rule?.operator ?? "contains");
  const field = fieldFor(fields, name, operator);
  const [typed, setTyped] = useState(rule ? toTyped(field.input, rule.pattern) : "");
  const [effect, setEffect] = useState<RuleDraft["effect"]>(rule?.meta.effect ?? "skip");
  const [points, setPoints] = useState(rule?.meta.points ?? SOFT_POINTS);
  const needsValue = operator !== "missing";
  const pattern = needsValue ? toPattern(field.input, typed, name) : "";
  const number = field.input === "number" || field.input === "percent";
  const valid = !needsValue || (!!pattern && (!number || Number.isFinite(Number(pattern))));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (valid) onSave({ field: name, operator, pattern, effect, points });
  };
  const choose = (next: string) => {
    const chosen = fieldFor(fields, next, operator);
    setName(next);
    setTyped("");
    if (!chosen.operators.includes(operator as Operator)) setOperator(chosen.operators[0]);
  };
  return (
    <form onSubmit={submit} className="rise @container grid gap-3 rounded-md border border-line-strong bg-canvas p-3.5">
      <div className="grid gap-3 @sm:grid-cols-2 @3xl:grid-cols-4">
        <Field label={t("learning.form.field")}>
          {(id) => (
            <Select id={id} value={name} onChange={(event) => choose(event.target.value)}>
              {(fields.some((item) => item.field === name) ? fields : [field, ...fields]).map((item) => (
                <option key={item.field} value={item.field}>
                  {item.label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label={t("learning.form.condition")}>
          {(id) => (
            <Select id={id} value={operator} onChange={(event) => setOperator(event.target.value)}>
              {field.operators.map((item) => (
                <option key={item} value={item}>
                  {t(`learning.operators.${item}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        {needsValue && (
          <Field label={t(number ? "learning.form.threshold" : "learning.form.value")} help={t(`learning.form.help.${field.input}`)}>
            {(id) => <Input id={id} inputMode={number ? "decimal" : undefined} value={typed} onChange={(event) => setTyped(event.target.value)} />}
          </Field>
        )}
        <Field label={t("learning.form.action")}>
          {(id) => (
            <div className="grid gap-2">
              <Select id={id} value={effect} onChange={(event) => setEffect(event.target.value as RuleDraft["effect"])}>
                <option value="skip">{t("learning.form.skip")}</option>
                <option value="penalty">{t("learning.form.penalty")}</option>
              </Select>
              {effect === "penalty" && (
                <label className="flex items-center gap-2 text-sm text-ink-secondary">
                  <Input type="number" min={1} max={60} value={points} onChange={(event) => setPoints(Math.min(60, Math.max(1, Math.round(Number(event.target.value)) || 1)))} className="w-20 tnum" />
                  {t("learning.form.points")}
                </label>
              )}
            </div>
          )}
        </Field>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-3">
        <p aria-live="polite" className="min-w-0 flex-1 basis-60 break-words">
          <span className="text-sm text-ink-secondary">{t("learning.form.preview")} </span>
          <span className="font-medium">{valid ? formatRuleHuman({ kind: "filter", field: name, operator, pattern, description: "", entity_type: type, meta: effect === "penalty" ? { effect, points } : {} }) : t("learning.form.incomplete")}</span>
        </p>
        <span className="flex gap-2">
          <Button size="sm" variant="ghost" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button size="sm" type="submit" variant="primary" busy={busy} disabled={!valid}>
            {t(rule ? "common.save" : "learning.filters.add")}
          </Button>
        </span>
      </div>
    </form>
  );
}
