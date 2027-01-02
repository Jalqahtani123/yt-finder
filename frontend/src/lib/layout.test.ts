import { expect, it } from "vitest";

const files = import.meta.glob<string>(["../**/*.tsx", "!../**/*.test.tsx"], { query: "?raw", import: "default", eager: true });
/** ml-2, -left-1, border-r, text-left: these stay on their side when a language is read from right to left. */
const PHYSICAL = /(?<![\w-])-?(?:ml|mr|pl|pr|left|right|border-l|border-r|rounded-l|rounded-r|scroll-ml|scroll-mr)-[\d[(a-z]|(?<![\w-])(?:border-l|border-r|text-left|text-right)(?![\w-])/;
/** Points on a picture of somebody else's page. They are where they are in every language. */
const PICTURE = ["../components/CoBrowse.tsx"];

it("lays everything out by start and end instead of left and right", () => {
  const wrong = Object.entries(files).flatMap(([file, text]) =>
    PICTURE.includes(file) ? [] : [...text.matchAll(/className=(?:"[^"]*"|\{[^}]*\})/g)].filter(([found]) => PHYSICAL.test(found)).map(([found]) => `${file}: ${found}`),
  );
  expect(Object.keys(files).length).toBeGreaterThan(60);
  expect(wrong).toEqual([]);
});
