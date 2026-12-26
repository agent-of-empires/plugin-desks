import { expect, test, vi } from "vitest";
import { createFiles, looksLike, progressOf, SLICE, type Reply } from "./files";

type Sent = { upload: string; at: number; size: number };
const make = (call: (q: Sent) => Promise<Reply>) =>
  createFiles({ call: (q) => call(q as Sent), picture: () => undefined, keep: () => {}, prepare: async (f) => ({ blob: f, name: f.name }), pause: async () => {} });
const file = (n: number, name = "a.txt") => new File([new Uint8Array(n)], name, { type: "text/plain" });

test("an upload goes on from the bytes that arrived, also after Retry", async () => {
  const at: number[] = [];
  let lost = 0;
  let down = false;
  let have = 0;
  const f = make(async (q) => {
    at.push(q.at);
    if (down) throw new Error("lost");
    if (q.at === have) have = Math.min(q.size, have + SLICE);
    if (at.length === 2 && !lost++) throw new Error("its reply was lost");
    return { got: have, ...(have === q.size ? { type: "text/plain" } : {}) };
  });
  f.add("ask build", [file(SLICE * 2 + 9)]);
  await vi.waitFor(() => expect(f.waits("ask build")).toBe(false));
  // the second slice arrived without its reply: asked for again, the worker says how far it is
  expect(at).toEqual([0, SLICE, SLICE, SLICE * 2]);
  down = true;
  have = 0;
  f.add("ask build", [file(SLICE + 1, "b.txt")]);
  await vi.waitFor(() => expect(progressOf(f.list("ask build"))).toEqual({ failed: true, again: true, text: "b.txt did not arrive." }));
  expect(f.busy()).toBe(true); // Retry needs the file, which goes with the page
  down = false;
  f.retry("ask build");
  await vi.waitFor(() => expect(f.waits("ask build")).toBe(false));
  expect(f.busy()).toBe(false);
});

test("the files of a question the desk refused are in its box again, unless new ones are", async () => {
  const f = make(async (q) => ({ got: q.size, type: "text/plain" }));
  f.add("ask build", [file(5)]);
  await vi.waitFor(() => expect(f.waits("ask build")).toBe(false));
  const was = f.list("ask build");
  f.sent("ask build", was.map((x) => x.id));
  expect(f.list("ask build")).toEqual([]);
  f.back("ask build");
  expect(f.list("ask build")).toEqual(was);
});

test("a file is told by its first bytes", () => {
  const of = (s: string, type = "") => looksLike(Uint8Array.from(s, (c) => c.charCodeAt(0)), type);
  expect(["\x89PNG\r\n", "\xff\xd8\xff", "\0\0\0\x18ftypheic", "%PDF-1.7", "hello"].map((s) => of(s))).toEqual(["png", "image", "image", "pdf", "other"]);
  expect(of("<svg ", "image/svg+xml")).toBe("other");
});

test("a file moved to another box while it is on its way arrives there; past four, the rest stay", async () => {
  let go = () => {};
  const held = new Promise<void>((r) => (go = r));
  const f = make(async (q) => (await held, { got: q.size, type: "text/plain" }));
  f.add("old", [file(5, "1"), file(5, "2"), file(5, "3")]);
  f.add("new", [file(5, "4"), file(5, "5")]);
  await vi.waitFor(() => expect(f.list("old")[0].stage).toBe("uploading"));
  f.move("old", "new");
  go();
  await vi.waitFor(() => expect(f.busy()).toBe(false));
  expect([f.list("new"), f.list("old")].map((l) => l.map((x) => `${x.name} ${x.stage}`))).toEqual([["4 ready", "5 ready", "1 ready", "2 ready"], ["3 ready"]]);
});
