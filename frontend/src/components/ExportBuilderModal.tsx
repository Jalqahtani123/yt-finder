import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Download } from "lucide-react";
import { useState } from "react";
import { api } from "../lib/api";
import { closeExport, filtersOf, shown, useExporting, type Dataset, type View } from "../lib/exporting";
import { whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { readJson, writeJson } from "../lib/storage";
import { toast, toastError } from "../lib/toast";
import { Modal } from "./Dialog";
import { LoadError } from "./Empty";
import { Button, Segmented, Skeleton, Switch } from "./ui";

interface Column {
  id: string;
  group: string;
  essential: boolean;
}
interface Preview {
  total: number;
  columns: Column[];
  rows: Record<string, unknown>[];
}
type Scope = "selected" | "view" | "all";

const KEY = "scoutos.export.columns.";
const stored = (dataset: Dataset): string[] | null => {
  const value = readJson(KEY + dataset);
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string") : null;
};

/** The ways of choosing rows that make sense for what is exported, with what the server needs for each. */
function scopesOf(dataset: Dataset, view: View | null, selected: number[]): Partial<Record<Scope, object>> {
  const own = view?.dataset === dataset;
  const related = own || (view && view.dataset !== "entities" && dataset !== "entities"); // the outreach log of creators, and the other way round
  return {
    ...(related && selected.length && { selected: { scope: "selected", ids: selected } }),
    ...(related && view?.ids && { view: { scope: "selected", ids: view.ids } }),
    ...(own && view.query !== undefined && { view: { scope: "filtered", filters: filtersOf(view.query) } }),
    all: { scope: "all" },
  };
}

function Builder({ view, selected }: { view: View | null; selected: number[] }) {
  const [dataset, setDataset] = useState<Dataset>(view?.dataset ?? "creators");
  const [wanted, setScope] = useState<Scope>(selected.length ? "selected" : "view");
  const [format, setFormat] = useState<"csv" | "json">("csv");
  const [bom, setBom] = useState(true);
  const [pretty, setPretty] = useState(false);
  const [columns, setColumns] = useState<Partial<Record<Dataset, string[]>>>({});
  const [busy, setBusy] = useState(false);

  const scopes = scopesOf(dataset, view, selected);
  const scope = scopes[wanted] ? wanted : "all";
  const body = { dataset, ...scopes[scope] };
  const { data, error, refetch } = useQuery({ queryKey: ["export", JSON.stringify(body)], queryFn: () => api.post<Preview>("/exports/preview", body), staleTime: 0, retry: false });
  const known = data?.columns ?? [];
  const before = columns[dataset] ?? stored(dataset);
  const chosen = before ? known.filter((column) => before.includes(column.id)) : known.filter((column) => column.essential);
  const has = (id: string) => chosen.some((column) => column.id === id);
  const choose = (ids: string[]) => {
    setColumns({ ...columns, [dataset]: ids });
    writeJson(KEY + dataset, ids);
  };
  const toggle = (id: string) => choose(known.filter((column) => (column.id === id ? !has(id) : has(column.id))).map((column) => column.id));

  const save = async () => {
    setBusy(true);
    try {
      const { token, name } = await api.post<{ token: string; name: string }>("/exports/prepare", { ...body, format, columns: chosen.map((column) => column.id), excel_bom: bom, pretty });
      // A plain link, so the file goes straight to the disk however large it is.
      const link = Object.assign(document.createElement("a"), { href: `/api/exports/file/${token}`, download: name });
      document.body.append(link);
      link.click();
      link.remove();
      toast(t("export.started", { name }));
      closeExport();
    } catch (problem) {
      toastError(problem);
      setBusy(false);
    }
  };
  const groups = [...new Set(known.map((column) => column.group))];
  return (
    <Modal
      open
      wide="full"
      onClose={closeExport}
      title={t("export.title")}
      footer={
        <>
          <Button onClick={closeExport}>{t("common.cancel")}</Button>
          <Button variant="primary" icon={<Download className="size-4" />} busy={busy} disabled={!data?.total || !chosen.length} onClick={() => void save()}>
            {t("export.download", { count: whole(data?.total ?? 0) })}
          </Button>
        </>
      }
    >
      <div className="grid gap-5 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div className="grid content-start gap-5">
          <section className="grid gap-1.5">
            <h3 className="text-sm font-medium">{t("export.dataset")}</h3>
            <div role="radiogroup" aria-label={t("export.dataset")} className="grid gap-1">
              {(["creators", "entities", "outreach"] as const).map((id) => (
                <Choice key={id} name="dataset" checked={dataset === id} label={t(`export.datasets.${id}`)} onPick={() => setDataset(id)} />
              ))}
            </div>
          </section>
          <section className="grid gap-1.5">
            <h3 className="text-sm font-medium">{t("export.scope")}</h3>
            <div role="radiogroup" aria-label={t("export.scope")} className="grid gap-1">
              {(["selected", "view", "all"] as const).map((id) => scopes[id] && <Choice key={id} name="scope" checked={scope === id} label={t(`export.scopes.${id}`)} count={id === "selected" ? whole(selected.length) : undefined} onPick={() => setScope(id)} />)}
            </div>
          </section>
          <section className="grid gap-2.5">
            <h3 className="text-sm font-medium">{t("export.format")}</h3>
            <Segmented label={t("export.format")} value={format} onChange={setFormat} items={[{ id: "csv", label: "CSV" }, { id: "json", label: "JSON" }]} />
            <div className="flex items-start gap-2.5 text-sm">
              <Switch checked={format === "csv" ? bom : pretty} onChange={format === "csv" ? setBom : setPretty} label={t(format === "csv" ? "export.bom" : "export.pretty")} />
              <span>
                <span className="block font-medium">{t(format === "csv" ? "export.bom" : "export.pretty")}</span>
                <span className="text-ink-secondary">{t(format === "csv" ? "export.bomHelp" : "export.prettyHelp")}</span>
              </span>
            </div>
          </section>
        </div>
        <div className="grid min-w-0 content-start gap-4">
          {error && !data ? (
            <LoadError error={error} retry={() => void refetch()} />
          ) : !data ? (
            <Skeleton className="h-64" />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <h3 className="text-sm font-medium">
                  {t("export.columns")} <span className="ms-1 font-normal text-ink-secondary tnum">{t("export.chosen", { count: chosen.length, total: known.length })}</span>
                </h3>
                <span className="ms-auto flex gap-1">
                  <Button size="sm" variant="ghost" onClick={() => choose(known.map((column) => column.id))}>
                    {t("export.all")}
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => choose(known.filter((column) => column.essential).map((column) => column.id))}>
                    {t("export.essential")}
                  </Button>
                </span>
              </div>
              <div className="grid gap-x-5 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
                {groups.map((group) => (
                  <fieldset key={group} className="min-w-0">
                    <legend className="mb-0.5 text-sm text-ink-secondary">{tCode("export.groups", group)}</legend>
                    {known.filter((column) => column.group === group).map((column) => (
                      <label key={column.id} className="flex min-h-7 items-center gap-2 text-sm max-md:min-h-11">
                        <input type="checkbox" className="size-4" checked={has(column.id)} onChange={() => toggle(column.id)} />
                        {tCode("export.names", column.id)}
                      </label>
                    ))}
                  </fieldset>
                ))}
              </div>
              <section aria-label={t("export.preview")} className="min-w-0">
                <p className="mb-1.5 text-sm text-ink-secondary">{!data.total ? t("export.empty") : !chosen.length ? t("export.pick") : t("export.previewOf", { count: data.rows.length, total: whole(data.total) })}</p>
                {data.total > 0 && chosen.length > 0 && (
                  <div tabIndex={0} role="region" aria-label={t("export.preview")} className="scroll-slim overflow-x-auto rounded-md border border-line">
                    <table className="text-sm">
                      <thead className="bg-sunken text-ink-secondary">
                        <tr>
                          {chosen.map((column) => (
                            <th key={column.id} scope="col" className="px-3 py-1.5 font-mono text-xs font-normal whitespace-nowrap">
                              {column.id}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {data.rows.map((row, index) => (
                          <tr key={index} className="border-t border-line">
                            {chosen.map((column) => (
                              <td key={column.id} className={clsx("max-w-56 truncate px-3 py-1.5", typeof row[column.id] === "number" && "tnum")}>
                                {shown(row[column.id])}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}

const Choice = ({ name, checked, label, count, onPick }: { name: string; checked: boolean; label: string; count?: string; onPick: () => void }) => (
  <label className={clsx("flex min-h-9 cursor-pointer items-center gap-2.5 rounded-md border px-3 text-sm max-md:min-h-11", checked ? "border-line-strong bg-sunken font-medium" : "border-line hover:border-line-strong")}>
    <input type="radio" name={name} className="size-4" checked={checked} onChange={onPick} />
    <span className="min-w-0 flex-1">{label}</span>
    {count && <span className="text-ink-secondary tnum">{count}</span>}
  </label>
);

/** Opened from anywhere with `openExport`. */
export function ExportBuilderModal() {
  const { view, open } = useExporting();
  return open && <Builder view={view} selected={open.selected} />;
}
