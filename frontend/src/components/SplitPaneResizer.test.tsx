import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it } from "vitest";
import { SplitPaneResizer } from "./SplitPaneResizer";

function Pane({ pane = "start" }: { pane?: "start" | "end" }) {
  const [width, setWidth] = useState(300);
  return <SplitPaneResizer label="Width of the list" pane={pane} width={width} onResize={(next) => setWidth(Math.min(520, Math.max(260, next)))} onReset={() => setWidth(272)} />;
}
const line = () => screen.getByRole("separator", { name: "Width of the list" });
const width = () => Number(line().getAttribute("aria-valuenow"));
const press = (key: string, shiftKey = false) => fireEvent.keyDown(line(), { key, shiftKey });
afterEach(() => document.documentElement.removeAttribute("dir"));

it("is moved with the keyboard alone", () => {
  render(<Pane />);
  expect(line().tabIndex).toBe(0);
  expect(line().getAttribute("aria-orientation")).toBe("vertical");
  press("ArrowRight");
  expect(width()).toBe(316);
  press("ArrowLeft", true);
  expect(width()).toBe(268);
  press("End");
  expect(width()).toBe(Number(line().getAttribute("aria-valuemax")));
  press("Home");
  expect(width()).toBe(Number(line().getAttribute("aria-valuemin")));
  fireEvent.doubleClick(line());
  expect(width()).toBe(272);
  expect(press("ArrowUp")).toBe(true); // not handled, so the page still scrolls
});

it("always moves the way the arrow points", () => {
  const { unmount } = render(<Pane pane="end" />);
  press("ArrowLeft"); // the line goes left, so the pane on the right gets wider
  expect(width()).toBe(316);
  unmount();
  document.documentElement.dir = "rtl";
  render(<Pane />);
  press("ArrowLeft");
  expect(width()).toBe(316);
});
