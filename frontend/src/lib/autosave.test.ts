import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { Autosave, PAUSE, type Saved } from "./autosave";

const KEY = "scoutos.noteDraft.creator.7";
beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

const make = (store: (body: string, before: Saved, over: boolean) => Promise<Saved>, saved: Saved = { id: 1, version: 1, body: "old" }) =>
  new Autosave({ key: KEY, slot: "1", saved, store, load: () => Promise.resolve({ id: 1, version: 5, body: "theirs" }) });
const fine = (body: string, before: Saved) => Promise.resolve({ id: 1, version: before.version + 1, body });

it("waits for a pause, then saves the last words once", async () => {
  const store = vi.fn(fine);
  const saver = make(store);
  for (const text of ["a", "ab", "abc"]) {
    saver.change(text);
    await vi.advanceTimersByTimeAsync(PAUSE - 100);
  }
  expect(saver.read().phase).toBe("editing");
  expect(store).not.toHaveBeenCalled();
  await vi.advanceTimersByTimeAsync(100);
  expect(store.mock.calls).toEqual([["abc", { id: 1, version: 1, body: "old" }, false]]);
  expect(saver.read()).toEqual({ text: "abc", phase: "saved" });
});

it("saves what was typed during a request with the version that request returned", async () => {
  const waiting: (() => void)[] = [];
  const store = vi.fn((body: string, before: Saved) => new Promise<Saved>((done) => waiting.push(() => done({ id: 1, version: before.version + 1, body }))));
  const saver = make(store);
  saver.change("first");
  await vi.advanceTimersByTimeAsync(PAUSE);
  saver.change("first and second");
  await vi.advanceTimersByTimeAsync(PAUSE);
  expect(store).toHaveBeenCalledTimes(1);
  waiting[0]();
  await vi.advanceTimersByTimeAsync(0);
  expect(store.mock.calls[1]).toEqual(["first and second", { id: 1, version: 2, body: "first" }, false]);
  waiting[1]();
  await vi.advanceTimersByTimeAsync(0);
  expect(saver.read().phase).toBe("saved");
});

it("keeps the words in this tab when saving fails, and finds them again", async () => {
  const saver = make(() => Promise.reject(new ApiError("offline", 0)));
  saver.change("precious");
  await vi.advanceTimersByTimeAsync(PAUSE);
  expect(saver.read()).toEqual({ text: "precious", phase: "failed" });
  expect(JSON.parse(sessionStorage.getItem(KEY)!)).toEqual({ 1: "precious" });
  const later = make(fine);
  expect(later.read()).toEqual({ text: "precious", phase: "failed" });
  await later.save();
  expect(later.read().phase).toBe("saved");
  expect(sessionStorage.getItem(KEY)).toBeNull();
});

it("asks when somebody else was faster", async () => {
  const store = vi.fn((body: string, before: Saved, over: boolean) => (over ? fine(body, before) : Promise.reject(new ApiError("changed", 409))));
  const saver = make(store);
  saver.change("mine");
  await vi.advanceTimersByTimeAsync(PAUSE);
  expect(saver.read().phase).toBe("conflict");
  await saver.save(true);
  expect(saver.read()).toEqual({ text: "mine", phase: "saved" });
  const other = make(store);
  other.change("mine again");
  await vi.advanceTimersByTimeAsync(PAUSE);
  await other.takeTheirs();
  expect(other.read()).toEqual({ text: "theirs", phase: "still" });
  expect(sessionStorage.getItem(KEY)).toBeNull();
});
