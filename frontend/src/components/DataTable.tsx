import clsx from "clsx";
import type { ReactNode } from "react";
import { usePhone } from "../hooks/useMedia";

export interface Column<T> {
  id: string;
  label: string;
  cell: (row: T) => ReactNode;
  /** Numbers line up on the right. */
  end?: boolean;
  className?: string;
}

interface Props<T> {
  label: string;
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string | number;
  /** What names the row. First in a table, the heading of a card. */
  head: Column<T>;
  /** Before everything else, such as a checkbox. */
  lead?: { header: ReactNode; cell: (row: T) => ReactNode };
  /** What can be done with a row. */
  actions?: (row: T) => ReactNode;
}

/** Rows and columns where there is room. On a phone each row is a card, so nothing is cut off or scrolled sideways. */
export function DataTable<T>({ label, rows, columns, rowKey, head, lead, actions }: Props<T>) {
  const phone = usePhone();
  if (phone)
    return (
      <ul aria-label={label} className="divide-y divide-line border-t border-line">
        {rows.map((row) => (
          <li key={rowKey(row)} className="flex gap-1 row">
            {lead && <span className="-ms-3 -mt-2.5 shrink-0">{lead.cell(row)}</span>}
            <div className="min-w-0 flex-1">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0 flex-1 font-medium break-words">{head.cell(row)}</div>
                {actions && <div className="-my-2 -me-2 flex shrink-0">{actions(row)}</div>}
              </div>
              <dl className="mt-1 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
                {columns.map((column) => {
                  const value = column.cell(row);
                  return value === null || value === "" || value === undefined ? null : (
                    <div key={column.id} className="contents">
                      <dt className="text-ink-secondary">{column.label}</dt>
                      <dd className={clsx("min-w-0 break-words", column.end && "tnum")}>{value}</dd>
                    </div>
                  );
                })}
              </dl>
            </div>
          </li>
        ))}
      </ul>
    );
  const cell = "row align-middle";
  return (
    <div className="scroll-slim overflow-x-auto border-t border-line">
      <table aria-label={label} className="w-full text-base">
        <thead className="text-sm text-ink-secondary">
          <tr>
            {lead && <th className={clsx(cell, "w-px pe-0!")}>{lead.header}</th>}
            {[head, ...columns].map((column) => (
              <th key={column.id} scope="col" className={clsx(cell, "font-medium whitespace-nowrap", column.end && "text-end")}>
                {column.label}
              </th>
            ))}
            {actions && <th className={clsx(cell, "w-px")} aria-hidden />}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)} className="border-t border-line hover:bg-sunken/60">
              {lead && <td className={clsx(cell, "pe-0!")}>{lead.cell(row)}</td>}
              <th scope="row" className={clsx(cell, "font-medium", head.className)}>
                {head.cell(row)}
              </th>
              {columns.map((column) => (
                <td key={column.id} className={clsx(cell, column.end && "text-end tnum", column.className)}>
                  {column.cell(row)}
                </td>
              ))}
              {actions && (
                <td className={clsx(cell, "py-0! whitespace-nowrap")}>
                  <span className="flex justify-end">{actions(row)}</span>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
