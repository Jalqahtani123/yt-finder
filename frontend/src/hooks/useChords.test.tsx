import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { useChords } from "./useChords";
import { useKeys } from "./useKeys";

const go = vi.fn();
const own = vi.fn();
beforeEach(() => [go, own].forEach((mock) => mock.mockClear()));

function Page({ dialog = false }) {
  useChords(go);
  useKeys((event) => {
    own(event.key); // a page with single keys of its own, such as the queue
    return true;
  });
  return (
    <>
      <p data-testid="page" />
      <input aria-label="text" />
      {dialog && <dialog open />}
    </>
  );
}
let clock = 1000;
function press(key: string, after = 100, on: Element = screen.getByTestId("page"), more: object = {}) {
  clock += after;
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...more });
  Object.defineProperty(event, "timeStamp", { value: clock });
  fireEvent(on, event);
}

it("goes to each page, and the second key does nothing else", () => {
  render(<Page />);
  for (const key of "dqmbolpis") {
    press("g");
    press(key);
  }
  expect(go.mock.calls.flat()).toEqual(["/", "/queue", "/map", "/browser", "/outreach", "/learning", "/plugins", "/integrations", "/settings"]);
  expect(own.mock.calls.flat()).toEqual(Array(9).fill("g"));
});

it("waits 800 ms and no longer", () => {
  render(<Page />);
  press("g");
  press("q", 800);
  expect(go).toHaveBeenCalledTimes(1);
  press("g");
  press("q", 801);
  expect(go).toHaveBeenCalledTimes(1);
  expect(own).toHaveBeenLastCalledWith("q");
});

it("starts again with another G, and a wrong key ends it", () => {
  render(<Page />);
  for (const key of ["g", "g", "m"]) press(key);
  expect(go).toHaveBeenLastCalledWith("/map");
  for (const key of ["g", "z", "m"]) press(key);
  expect(go).toHaveBeenCalledTimes(1);
});

it("leaves typing, browser shortcuts and dialogs alone", () => {
  const { rerender } = render(<Page />);
  const field = screen.getByLabelText("text");
  press("g", 100, field);
  press("q", 100, field);
  press("g");
  press("q", 100, undefined, { ctrlKey: true });
  press("g", 100, undefined, { metaKey: true });
  press("q");
  rerender(<Page dialog />);
  press("g");
  press("q");
  expect(go).not.toHaveBeenCalled();
});
