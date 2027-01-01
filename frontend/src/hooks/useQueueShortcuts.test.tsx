import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { useQueueShortcuts, type QueueKeys } from "./useQueueShortcuts";

const keys = { move: vi.fn(), approve: vi.fn(), reject: vi.fn(), skip: vi.fn(), details: vi.fn(), write: vi.fn(), mark: vi.fn(), open: vi.fn() } satisfies QueueKeys;
const calls = () => Object.entries(keys).flatMap(([name, key]) => key.mock.calls.map((args: unknown[]) => [name, ...args].join(" ")));
beforeEach(() => Object.values(keys).forEach((key) => key.mockClear()));

function Page({ arrows = true, dialog = false }) {
  useQueueShortcuts(keys, arrows);
  return (
    <>
      <p data-testid="page" />
      <button>Approve</button>
      <input aria-label="text" />
      <input type="checkbox" aria-label="mark" />
      <textarea aria-label="area" />
      <select aria-label="choice" />
      <div data-testid="rich" contentEditable="true" suppressContentEditableWarning />
      {dialog && <dialog open />}
    </>
  );
}
const press = (key: string, more: object = {}, on: Element = screen.getByTestId("page")) => fireEvent.keyDown(on, { key, bubbles: true, ...more });

it("has one key for each decision", () => {
  render(<Page />);
  for (const key of ["j", "ArrowDown", "k", "ArrowUp", "a", "r", "s", "d", "e", "x", " "]) press(key);
  press("A", { shiftKey: true });
  expect(calls().sort()).toEqual(["approve false", "approve true", "details", "mark", "move -1", "move -1", "move 1", "move 1", "open", "reject", "skip", "write"]);
});

it("never acts on what someone types", () => {
  render(<Page />);
  for (const place of [...["text", "area", "choice"].map((name) => screen.getByLabelText(name)), screen.getByTestId("rich")]) for (const key of "jkarsdex") press(key, {}, place);
  expect(calls()).toEqual([]);
});

it("goes on after a checkbox was clicked, which still takes Space itself", () => {
  render(<Page />);
  for (const key of ["x", "j", "ArrowDown", " "]) press(key, {}, screen.getByLabelText("mark"));
  expect(calls()).toEqual(["move 1", "move 1", "mark"]);
});

it("is silent under a dialog and with Ctrl, Cmd or Alt", () => {
  const { rerender } = render(<Page dialog />);
  for (const key of "jkarsdex") press(key);
  rerender(<Page />);
  for (const held of ["ctrlKey", "metaKey", "altKey"]) press("a", { [held]: true });
  expect(calls()).toEqual([]);
});

it("leaves Space to a button that has the focus, and the arrows to the page where there is no list", () => {
  render(<Page arrows={false} />);
  press(" ", {}, screen.getByRole("button"));
  press("ArrowDown");
  press("j");
  expect(calls()).toEqual(["move 1"]);
});
