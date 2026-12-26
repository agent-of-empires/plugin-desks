import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { createDrafts } from "./drafts";
import type { Files } from "./files";
import { initialState, type DeskState } from "./model";

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

function make() {
  let state: DeskState = { ...initialState, desk: "build" };
  let gone = ["f1"];
  const sent: { text: string; gone: string[] }[] = [];
  const net = { up: false, can: true };
  const files = { list: () => [], boxes: () => [], version: () => 0, dropped: () => gone.splice(0) } as unknown as Files;
  const drafts = createDrafts({
    get: () => state,
    dispatch: () => {},
    files,
    ask: () => true,
    can: () => net.can,
    load: async () => ({}),
    save: async (p) => {
      sent.push(p as { text: string; gone: string[] });
      if (!net.up) throw new Error("no network");
    },
  });
  const type = (text: string) => {
    state = { ...state, typed: { build: { text } } };
    drafts.changed();
  };
  const set = (a: Partial<DeskState>) => {
    state = { ...state, ...a };
    drafts.changed();
  };
  return { sent, net, type, set, drafts, drop: (id: string) => (gone = [id]) };
}

test("a save that failed goes again by itself, with the files taken out, also one that empties the box", async () => {
  const { sent, net, type, drop } = make();
  type("my words");
  await vi.advanceTimersByTimeAsync(1000);
  expect(sent).toMatchObject([{ text: "my words", gone: ["f1"] }]);
  net.up = true;
  await vi.advanceTimersByTimeAsync(4000);
  expect(sent.slice(1)).toMatchObject([{ text: "my words", gone: ["f1"] }]);
  net.up = false;
  drop("f2");
  type("");
  await vi.advanceTimersByTimeAsync(1000);
  net.up = true;
  await vi.advanceTimersByTimeAsync(4000);
  expect(sent.slice(2)).toMatchObject([{ text: "", gone: ["f2"] }, { text: "", gone: ["f2"] }]);
  await vi.advanceTimersByTimeAsync(20_000);
  expect(sent).toHaveLength(4);
});

test("what was typed while the page could not save goes once it can", async () => {
  const { sent, net, type, drafts } = make();
  net.up = true;
  net.can = false;
  type("offline words");
  await vi.advanceTimersByTimeAsync(5000);
  expect(sent).toEqual([]);
  net.can = true;
  drafts.changed();
  await vi.advanceTimersByTimeAsync(1000);
  expect(sent).toMatchObject([{ text: "offline words" }]);
});

test("a reply typed just before another desk is opened is kept, and cleared once it went out there", async () => {
  const { sent, net, set } = make();
  net.up = true;
  set({ drafts: { "w1@2": "half a re" } });
  await vi.advanceTimersByTimeAsync(100);
  set({ desk: "review", drafts: {}, kept: { build: { drafts: { "w1@2": "half a reply" } } } });
  await vi.advanceTimersByTimeAsync(1000);
  expect(sent).toMatchObject([{ box: "reply build w1@2", text: "half a reply" }]);
  set({ kept: { build: { drafts: {} } } });
  await vi.advanceTimersByTimeAsync(1000);
  expect(sent.slice(1)).toMatchObject([{ box: "reply build w1@2", text: "" }]);
});
