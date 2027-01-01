import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { dismiss, toast, UNDO_FOR } from "../lib/toast";
import { useUndoable } from "../lib/undo";
import { Toaster } from "./Toaster";

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  for (let id = 0; id < 50; id++) act(() => dismiss(id));
  vi.useRealTimers();
});

const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
const show = (message: string, tone: "positive" | "danger" = "positive", run?: () => unknown) => act(() => toast(message, tone, run && { label: "Undo", run }));
const card = (message: string) => screen.getByText(message).closest<HTMLElement>("[data-toast]")!;

it("offers Undo for five seconds", async () => {
  render(<Toaster />);
  show("Rejected Quiet Pixel", "positive", () => undefined);
  await pass(UNDO_FOR - 10);
  expect(screen.getByRole("button", { name: "Undo" })).toBeVisible();
  await pass(20);
  expect(screen.queryByText("Rejected Quiet Pixel")).toBeNull();
});

it("stops the clock under the pointer and goes on with what was left", async () => {
  render(<Toaster />);
  show("Skipped", "positive", () => undefined);
  await pass(3000);
  fireEvent.pointerEnter(card("Skipped"));
  await pass(60_000);
  expect(screen.getByText("Skipped")).toBeVisible();
  fireEvent.pointerLeave(card("Skipped"));
  await pass(1900);
  expect(screen.getByText("Skipped")).toBeVisible();
  await pass(200);
  expect(screen.queryByText("Skipped")).toBeNull();
});

it("stops the clock while the keyboard is on it, also when the pointer leaves", async () => {
  render(<Toaster />);
  show("Skipped", "positive", () => undefined);
  act(() => screen.getByRole("button", { name: "Undo" }).focus());
  fireEvent.pointerEnter(card("Skipped"));
  fireEvent.pointerLeave(card("Skipped"));
  await pass(60_000);
  expect(screen.getByText("Skipped")).toBeVisible();
  act(() => screen.getByRole("button", { name: "Undo" }).blur());
  await pass(UNDO_FOR + 10);
  expect(screen.queryByText("Skipped")).toBeNull();
});

it("shows three at most and lets the oldest go", () => {
  render(<Toaster />);
  for (const text of ["one", "two", "three", "four"]) show(text);
  expect(screen.queryByText("one")).toBeNull();
  expect(["two", "three", "four"].map((text) => !!screen.queryByText(text))).toEqual([true, true, true]);
});

it("announces errors at once and everything else when there is time", () => {
  render(<Toaster />);
  show("Saved");
  show("That did not work", "danger");
  expect(screen.getByRole("status")).toHaveTextContent("Saved");
  expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
  expect(screen.getByRole("alert")).toHaveTextContent("That did not work");
  expect(screen.getByRole("alert")).toHaveAttribute("aria-live", "assertive");
});

it("says so when an Undo fails, and loads the list again", async () => {
  const client = new QueryClient();
  const load = vi.spyOn(client, "invalidateQueries");
  const undo = vi.fn(() => Promise.reject(new Error("Someone else changed this since")));
  const Delete = () => {
    const undoable = useUndoable("learning");
    return <button onClick={() => void undoable({ run: () => Promise.resolve(), undo, message: "Rule deleted" })}>Delete</button>;
  };
  render(
    <QueryClientProvider client={client}>
      <Delete />
      <Toaster />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByText("Delete"));
  await pass(0);
  load.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  await pass(0);
  expect(undo).toHaveBeenCalledOnce();
  expect(screen.getByRole("alert")).toHaveTextContent("Someone else changed this since");
  expect(load).toHaveBeenCalledWith({ queryKey: ["learning"] });
});
