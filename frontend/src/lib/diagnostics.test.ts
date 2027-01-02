import { expect, it } from "vitest";
import { describeCrash, isMissingPart, scrub } from "./diagnostics";

const made = (...parts: string[]) => parts.join(""); // so that no key-like text stands in the repository

it.each([
  ["Cookie: scoutos_session=abc; other=1", "abc"],
  ["Authorization: Bearer eyJhbGciOi.payload", "payload"],
  ["sent with bearer abc.def-123", "abc.def"],
  ['{"api_key": "short1", "password":"hunter2"}', "hunter2"],
  ["TRACKING_TOKEN=x1 SMTP_PASSWORD=letmein", "letmein"],
  ["OLLAMA_BASE_URL=http://10.0.0.2:11434", "10.0.0.2"],
  ["cannot read hello@quietpixel.example", "quietpixel"],
  [made("key ", "sk-", "ant-", "q7".repeat(8)), "q7q7"],
  [made("fernet ", "gAAAA", "Bm".repeat(20)), "BmBm"],
  ["GET /api/creators?search=Jane+Doe&status=all", "Jane"],
])("takes out what is personal or secret: %s", (text, secret) => {
  expect(scrub(text)).not.toContain(secret);
});

it("leaves what helps to find the fault", () => {
  const text = "Cannot read properties of undefined (reading 'kpis')\n    at Learning (http://localhost:8088/assets/Learning-B1x9.js:1:2040)";
  expect(scrub(text)).toBe(text);
});

it("says where it happened without the query, and cuts long stacks", () => {
  history.replaceState(null, "", "/queue?search=Jane#x");
  const report = describeCrash(new TypeError("x is not a function for jane@doe.example"), "\n    at Thing".repeat(400));
  expect(report).toContain("Route: /queue\n");
  expect(report).toContain("TypeError: x is not a function");
  expect(report).not.toMatch(/jane|search/i);
  expect(report.length).toBeLessThan(2400);
  history.replaceState(null, "", "/b/a-secret-share-token");
  expect(describeCrash("odd")).not.toContain("secret-share");
});

it("knows when a part of the program could not be fetched, in every browser's words", () => {
  for (const text of ["Failed to fetch dynamically imported module: http://x/assets/Map-1.js", "error loading dynamically imported module: x", "Importing a module script failed."]) expect(isMissingPart(new TypeError(text))).toBe(true);
  expect(isMissingPart(new TypeError("Failed to fetch"))).toBe(false);
  expect(isMissingPart("text")).toBe(false);
});
