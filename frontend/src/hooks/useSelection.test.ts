import { act, renderHook } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { useSelection } from "./useSelection";

const set = (order: number[]) => renderHook(({ order }) => useSelection(order), { initialProps: { order } });

test("Shift marks everything between, in the order of the list, both ways", () => {
  const clear = vi.fn();
  vi.spyOn(window, "getSelection").mockReturnValue({ removeAllRanges: clear } as unknown as Selection);
  const { result } = set([9, 4, 7, 1, 8]);
  act(() => result.current.toggle(4));
  act(() => result.current.toggle(1, true));
  expect(result.current.ids).toEqual([4, 7, 1]);
  expect(clear).toHaveBeenCalled();
  act(() => result.current.toggle(9, true));
  expect(result.current.ids).toEqual([9, 4, 7, 1]);
  act(() => result.current.toggle(7, true)); // it was marked, so the whole stretch is unmarked
  expect(result.current.ids).toEqual([1]);
});

test("Shift without a first row marks one", () => {
  const { result } = set([1, 2, 3]);
  act(() => result.current.toggle(3, true));
  expect(result.current.ids).toEqual([3]);
});

test("all, some and none", () => {
  const { result } = set([1, 2, 3]);
  expect(result.current.all).toBe(false);
  act(() => result.current.toggle(2));
  expect(result.current.all).toBe("mixed");
  act(() => result.current.toggleAll());
  expect(result.current.ids).toEqual([1, 2, 3]);
  expect(result.current.all).toBe(true);
  act(() => result.current.toggleAll());
  expect(result.current.ids).toEqual([]);
  expect(set([]).result.current.all).toBe(false);
});

test("a row that left the list is not acted on", () => {
  const { result, rerender } = set([1, 2, 3]);
  act(() => result.current.toggleAll());
  rerender({ order: [3, 1] });
  expect(result.current.ids).toEqual([3, 1]);
  expect(result.current.has(2)).toBe(false);
});
