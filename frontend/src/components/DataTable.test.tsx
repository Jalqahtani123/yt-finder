import { render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { DataTable, type Column } from "./DataTable";

const rows = [
  { id: 1, name: "bad.example", why: "Spam", hits: 3 },
  { id: 2, name: "other.example", why: "", hits: 0 },
];
type Row = (typeof rows)[number];
const columns: Column<Row>[] = [
  { id: "why", label: "Why", cell: (row) => row.why },
  { id: "hits", label: "Hits", cell: (row) => row.hits, end: true },
];
const table = () => <DataTable label="Blocked" rows={rows} rowKey={(row) => row.id} head={{ id: "name", label: "Value", cell: (row) => row.name }} columns={columns} actions={(row) => <button>{`Remove ${row.name}`}</button>} />;
const width = (phone: boolean) => vi.stubGlobal("matchMedia", (query: string) => ({ matches: phone === query.includes("max-width"), media: query, addEventListener: () => undefined, removeEventListener: () => undefined }));
afterEach(() => vi.unstubAllGlobals());

it("is a table with row headers where there is room", () => {
  width(false);
  render(table());
  const grid = screen.getByRole("table", { name: "Blocked" });
  expect(within(grid).getAllByRole("columnheader").map((cell) => cell.textContent).filter(Boolean)).toEqual(["Value", "Why", "Hits"]);
  expect(within(grid).getByRole("rowheader", { name: "bad.example" })).toBeVisible();
});

it("is a list of cards on a phone that names every value and leaves out empty ones", () => {
  width(true);
  render(table());
  expect(screen.queryByRole("table")).toBeNull();
  const [first, second] = within(screen.getByRole("list", { name: "Blocked" })).getAllByRole("listitem");
  expect(first).toHaveTextContent("bad.exampleRemove bad.exampleWhySpamHits3");
  expect(second).toHaveTextContent("Hits0");
  expect(second).not.toHaveTextContent("Why");
  expect(within(second).getByRole("button", { name: "Remove other.example" })).toBeVisible();
});
