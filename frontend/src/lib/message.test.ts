import { expect, test } from "vitest";
import { holes, measure, pieces, resolved } from "./message";

const known = { first_name: "Sam", recent_video: "A day at sea", tracking_code: "" };

test("60 words are about 18 seconds of reading", () => {
  expect(measure("word ".repeat(60))).toEqual({ words: 60, characters: 299, seconds: 18 });
  expect(measure("").words).toBe(0);
  expect(measure("").seconds).toBe(1);
  expect(measure("one\n\n two\tthree ")).toMatchObject({ words: 3 });
  expect(measure("🙂🙂").characters).toBe(2);
});

test("placeholders are filled in, and a hole stays visible", () => {
  const text = "Hi {{first_name}}, about “{{ recent_video }}”: use {{tracking_code}}. {{nickname}}";
  expect(resolved(text, known)).toBe("Hi Sam, about “A day at sea”: use {{tracking_code}}. {{nickname}}");
  expect(holes(known, text, "{{nickname}} {{first_name}}")).toEqual(["tracking_code", "nickname"]);
  expect(pieces("{{first_name}}", known)).toEqual([{ name: "first_name", value: "Sam" }]);
  expect(pieces("no holes", known)).toEqual([{ text: "no holes" }]);
  expect(pieces("", known)).toEqual([]);
});

test("a value is never read as another placeholder", () => {
  expect(resolved("{{a}}", { a: "{{b}}", b: "x" })).toBe("{{b}}");
});
