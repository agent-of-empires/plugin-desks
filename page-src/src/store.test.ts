import { describe, expect, it, vi } from "vitest";
import { deskPayload, PLUGIN, reviewPayload, uiBody } from "../harness/fixtures";
import type { Bridge } from "./bridge";
import { INSTRUCTIONS } from "./model";
import { createDeskStore } from "./store";

const PRESSED = ["notify.set", "orch.set", "desk.set", "instructions.restore"];

describe("a page action that fails after the desk was switched", () => {
  const setters = [
    ["setNotify", "notify", (s: ReturnType<typeof createDeskStore>) => s.setNotify(true)],
    ["setOrchSettings", "orch", (s: ReturnType<typeof createDeskStore>) => s.setOrchSettings({ agent: "pi", model: "aoe-free" })],
    ["setOn", "power", (s: ReturnType<typeof createDeskStore>) => s.setOn(false)],
    ["restoreInstructions", INSTRUCTIONS, (s: ReturnType<typeof createDeskStore>) => s.restoreInstructions(1)],
  ] as const;

  it.each(setters)("%s puts its failure on the desk it was pressed on", async (_name, key, press) => {
    const fail: { reject?: (e: Error) => void } = {};
    let open = "build";
    const acks: Record<string, string> = {};
    const bridge: Bridge = {
      ready: Promise.resolve(),
      async call<T>(method: string, params?: object): Promise<T> {
        if (method === "plugins.uiState") return uiBody({ build: deskPayload(), review: reviewPayload() }, undefined, open, acks) as T;
        const a = params as { method: string; params: { desk: string; by: string } };
        if (method === "action" && PRESSED.includes(a.method)) return new Promise<T>((_ok, no) => (fail.reject = no));
        // a desk that never comes is asked for again and again, also after the last test
        if (method === "action" && a.method === "desk.open") acks[a.params.by] = open = a.params.desk;
        return null as T;
      },
      subscribe(l) {
        l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: "build" });
        return () => {};
      },
    };
    const store = createDeskStore(bridge, 60_000);
    store.start();
    await store.poll();
    expect(store.get().desk).toBe("build");
    const done = press(store);
    store.openDesk("review");
    expect(store.get().desk).toBe("review");
    fail.reject?.(new Error("refused"));
    await done;
    expect(store.get().kept.build?.msgs?.[key]).toMatch(/refused/);
    expect(store.get().kept.build?.busy?.[key]).toBeUndefined();
    expect(store.get().msgs[key]).toBeUndefined();
  });
});

describe("the cards of a label", () => {
  const settled = () => new Promise((r) => setTimeout(r));
  const rows = [{ desk: "build", key: "w1", n: 1, title: "A card", buttons: ["Merge"] }];
  /** a store with a label open, and its reads, each to settle by hand */
  async function opened() {
    const reads: { ok(x: unknown): void; no(e: Error): void }[] = [];
    const bridge: Bridge = {
      ready: Promise.resolve(),
      async call<T>(method: string, params?: object): Promise<T> {
        if (method === "request" && (params as { params: { label?: string } }).params.label) return new Promise<T>((ok, no) => reads.push({ ok: ok as (x: unknown) => void, no }));
        return (method === "plugins.uiState" ? uiBody({ build: deskPayload(), review: reviewPayload() }, undefined, "build") : null) as T;
      },
      subscribe(l) {
        l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: null });
        return () => {};
      },
    };
    const store = createDeskStore(bridge, 60_000);
    store.start();
    await settled(); // its first poll
    store.openLabel("docs");
    return { store, reads };
  }

  it("a read slower than the polls still shows, and an older one never replaces a newer", async () => {
    const { store, reads } = await opened();
    await store.poll();
    await store.poll();
    expect(reads).toHaveLength(3);
    reads[1]!.ok({ rows });
    await settled();
    expect(store.get().group?.rows).toEqual(rows);
    reads[0]!.ok({ rows: [] });
    await settled();
    expect(store.get().group?.rows).toEqual(rows);
  });

  it("a failed read's message goes once the cards are here", async () => {
    const { store, reads } = await opened();
    reads[0]!.no(new Error("timeout"));
    await settled();
    expect(store.get().group?.why).toMatch(/timeout/);
    await store.poll();
    reads[1]!.ok({ rows });
    await settled();
    expect(store.get().group).toMatchObject({ rows, why: "" });
  });
});

it("a desk shows once the text kept of it is here, never with an empty box that fills later", async () => {
  let kept = (_: unknown) => {};
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      if (method === "request" && (params as { params: { drafts?: boolean } }).params.drafts) return new Promise<T>((ok) => (kept = ok as (x: unknown) => void));
      return (method === "plugins.uiState" ? uiBody({ build: deskPayload() }, undefined, "build") : null) as T;
    },
    subscribe(l) {
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: "build" });
      return () => {};
    },
  };
  const store = createDeskStore(bridge, 60_000);
  store.start();
  await new Promise((r) => setTimeout(r, 20));
  expect(store.get().payload).toBeFalsy();
  kept({ drafts: { "reply build w1@2": { text: "Like th", files: [], at: 1 } } });
  await new Promise((r) => setTimeout(r));
  expect(store.get().payload).toBeTruthy();
  expect(store.get().drafts["w1@2"]).toBe("Like th");
});

describe("a no-card reply's draft", () => {
  const replyBox = "reply build w11@0";
  /** A store on the done item w11; its answer is held until `release` when hold is set. */
  const make = (hold: boolean) => {
    const payload = deskPayload("w11");
    let release: (() => void) | undefined;
    let seen = () => {};
    const called = new Promise<void>((ok) => (seen = ok));
    const bridge: Bridge = {
      ready: Promise.resolve(),
      async call<T>(method: string, params?: object): Promise<T> {
        if (method === "plugins.uiState") return uiBody({ build: payload }, undefined, "build") as T;
        if (method === "request") return ("upload" in (params as { params: object }).params ? { got: 2, type: "text/plain" } : {}) as T;
        if (method === "action" && (params as { method: string }).method === "answer") {
          const take = async () => {
            const it = payload.items!.find((x) => x.key === "w11")!;
            Object.assign(it, { stage: "working", state: "active", updatedAt: "2026-12-10T14:30:00Z" });
            payload.ctx = { ...payload.ctx!, rev: payload.ctx!.rev! + 1 };
            await store.poll();
          };
          if (!hold) return (await take(), null) as T;
          seen();
          await new Promise<void>((ok) => (release = () => void take().then(ok)));
        }
        return null as T;
      },
      subscribe(l) {
        l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: "build" });
        return () => {};
      },
    };
    const store = createDeskStore(bridge, 60_000);
    store.start();
    return { store, called, release: () => release?.() };
  };

  it("clears the submitted text and files once the worker took it", async () => {
    const { store } = make(false);
    await store.poll();
    store.dispatch({ type: "draft", key: "w11@0", text: "Please reopen this." });
    store.files.add(replyBox, [new File(["x\n"], "a.log", { type: "text/plain" })]);
    await vi.waitFor(() => expect(store.files.waits(replyBox)).toBe(false));
    await store.answer("w11");
    await vi.waitFor(() => expect(store.get().drafts["w11@0"]).toBeUndefined());
    expect(store.files.list(replyBox)).toEqual([]);
  });

  it("keeps newer text and files added while it was sent", async () => {
    const { store, called, release } = make(true);
    await store.poll();
    store.dispatch({ type: "draft", key: "w11@0", text: "Please reopen this." });
    store.files.add(replyBox, [new File(["x\n"], "a.log", { type: "text/plain" })]);
    await vi.waitFor(() => expect(store.files.waits(replyBox)).toBe(false));
    const answering = store.answer("w11");
    await called;
    store.dispatch({ type: "draft", key: "w11@0", text: "A newer thought." });
    store.files.add(replyBox, [new File(["y\n"], "b.log", { type: "text/plain" })]);
    await vi.waitFor(() => expect(store.files.waits(replyBox)).toBe(false));
    release();
    await answering;
    await vi.waitFor(() => expect(store.files.list(replyBox).map((f) => f.name)).toEqual(["b.log"]));
    expect(store.get().drafts["w11@0"]).toBe("A newer thought.");
  });
});

it("a question refused before the click's own reply came has its files in the box again", async () => {
  const payload = deskPayload();
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      if (method === "plugins.uiState") return uiBody({ build: payload }, undefined, "build") as T;
      if (method === "request") return ("upload" in (params as { params: object }).params ? { got: 2, type: "text/plain" } : {}) as T;
      if (method === "action" && (params as { method: string }).method === "ask") {
        Object.assign(payload.ctx!, { rev: payload.ctx!.rev! + 1, msgAt: { "ask:w1": "2026-12-10T14:00:00Z" } });
        await store.poll();
      }
      return null as T;
    },
    subscribe(l) {
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: "build" });
      return () => {};
    },
  };
  const store = createDeskStore(bridge, 60_000);
  store.start();
  await store.poll();
  store.files.add("ask build w1", [new File(["x\n"], "a.log", { type: "text/plain" })]);
  await vi.waitFor(() => expect(store.files.waits("ask build w1")).toBe(false));
  await store.ask("w1", undefined, "Why?");
  expect(store.get().typed["build w1"]).toMatchObject({ text: "Why?", sent: false });
  expect(store.files.list("ask build w1").map((f) => f.name)).toEqual(["a.log"]);
});
