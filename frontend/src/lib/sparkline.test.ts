import { expect, test } from "vitest";
import { spark } from "./sparkline";

const numbers = (text: string) => text.split(/[ ,]/).filter(Boolean).map(Number);

test.each([
  ["nothing", []],
  ["one value", [5]],
  ["equal values", [3, 3, 3]],
  ["zeros", [0, 0]],
  ["below and above zero", [-40, 12, 900, -3]],
  ["values that are not numbers", [Number.NaN, 4, Number.POSITIVE_INFINITY, 9]],
  ["tiny differences", [1e-12, 2e-12]],
])("%s never puts NaN into the drawing", (_, values) => {
  const { line, area, dot } = spark(values);
  for (const text of [line, area]) expect(numbers(text).every(Number.isFinite)).toBe(true);
  if (dot) expect(Number.isFinite(dot.x) && Number.isFinite(dot.y)).toBe(true);
  for (const [x, y] of [...line.matchAll(/([\d.]+),([\d.]+)/g)].map(([, x, y]) => [Number(x), Number(y)])) {
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x).toBeLessThanOrEqual(84);
    expect(y).toBeGreaterThanOrEqual(0);
    expect(y).toBeLessThanOrEqual(24);
  }
});

test("no values draw nothing, one is a dot in the middle, equal ones a centred line", () => {
  expect(spark([])).toEqual({ line: "", area: "", dot: null });
  expect(spark([5])).toEqual({ line: "", area: "", dot: { x: 42, y: 12 } });
  expect(spark([3, 3])).toEqual({ line: "3,12 81,12", area: "", dot: { x: 81, y: 12 } });
});

test("the highest value is on top and the line ends in the dot", () => {
  const { line, area, dot } = spark([1, 5, 3]);
  expect(line).toBe("3,21 42,3 81,12");
  expect(area.startsWith("3,24 ") && area.endsWith(" 81,24")).toBe(true);
  expect(dot).toEqual({ x: 81, y: 12 });
});
