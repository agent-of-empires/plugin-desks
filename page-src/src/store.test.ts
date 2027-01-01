import { describe, expect, it, vi } from "vitest";
import { deskPayload, PLUGIN, reviewPayload, uiBody } from "../harness/fixtures";
import type { Bridge } from "./bridge";
import { INSTRUCTIONS } from "./model";
import { createDeskStore, OmittedDoneMismatch } from "./store";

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

it("an added desk counts as added, also when another one is opened right after it", async () => {
  let open = "build";
  const acks: Record<string, string> = {};
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      if (method === "plugins.uiState") return uiBody({ build: deskPayload(), review: reviewPayload() }, undefined, open, { ...acks }) as T;
      const a = params as { method: string; params: { desk: string; by: string } };
      if (method === "action" && a.params.by) acks[a.params.by] = open = a.method === "desk.add" ? "review" : a.params.desk;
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
  const added = store.changeDesks("desk.add", { starters: ["review"] });
  await store.poll();
  expect(store.get().desk).toBe("review");
  store.openDesk("build");
  await store.poll();
  expect(await added).toBe(true);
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

describe("the omitted done cards", () => {
  const bridgeOf = (request: (params: object) => unknown) => {
    const bridge: Bridge = {
      ready: Promise.resolve(),
      async call<T>(method: string, params?: object): Promise<T> {
        if (method === "plugins.uiState") return uiBody({ build: deskPayload() }, undefined, "build") as T;
        if (method === "request") return request((params as { params: object }).params) as T;
        return null as T;
      },
      subscribe() {
        return () => {};
      },
    };
    return createDeskStore(bridge, 60_000);
  };

  it("rejects a failed reply and reads again once the lock clears", async () => {
    let calls = 0;
    const store = bridgeOf(() => {
      calls++;
      if (calls === 1) return { ok: false, error: "waiting for the data folder lock" };
      return { rows: [{ key: "w12", title: "Done" }], more: false };
    });
    await expect(store.readOmittedDone("build")).rejects.toThrow("waiting for the data folder lock");
    await expect(store.readOmittedDone("build")).resolves.toEqual([{ key: "w12", title: "Done" }]);
  });

  it("rejects a reply with no rows", async () => {
    const store = bridgeOf(() => ({ ok: true }));
    await expect(store.readOmittedDone("build")).rejects.toThrow("Could not read them.");
  });

  it("follows the pages in order with snapshotId", async () => {
    const pages = [
      { rows: [{ key: "a", title: "A" }], more: true, snapshotId: "snap_1" },
      { rows: [{ key: "b", title: "B" }], more: false, snapshotId: "snap_1" },
    ];
    const seen: unknown[] = [];
    const store = bridgeOf((params) => {
      seen.push(params);
      return pages.shift();
    });
    await expect(store.readOmittedDone("build")).resolves.toEqual([{ key: "a", title: "A" }, { key: "b", title: "B" }]);
    expect(seen).toEqual([{ desk: "build", done: true }, { desk: "build", done: true, from: 1, snapshotId: "snap_1" }]);
  });

  it("rejects a failed continuation instead of returning partial rows", async () => {
    const pages = [
      { rows: [{ key: "a", title: "A" }], more: true, snapshotId: "snap_1" },
      { ok: false, error: "The desk is not running; try again." },
    ];
    const store = bridgeOf(() => pages.shift());
    await expect(store.readOmittedDone("build")).rejects.toThrow("The desk is not running; try again.");
  });

  it("rejects rows for another payload revision and accepts matching ones", async () => {
    const store = bridgeOf(() => ({ rows: [{ key: "w12", title: "Done" }], more: false, rev: "rev-b" }));
    await expect(store.readOmittedDone("build", "rev-a")).rejects.toThrow(OmittedDoneMismatch);
    await expect(store.readOmittedDone("build", "rev-b")).resolves.toEqual([{ key: "w12", title: "Done" }]);
  });

  it("starts the read again when the worker resets the continuation", async () => {
    const pages = [
      { rows: [{ key: "a", title: "A" }], more: true },
      { rows: [{ key: "b", title: "B" }], more: true, reset: true },
      { rows: [{ key: "c", title: "C" }], more: false },
    ];
    const seen: unknown[] = [];
    const store = bridgeOf((params) => {
      seen.push(params);
      return pages.shift();
    });
    await expect(store.readOmittedDone("build")).resolves.toEqual([{ key: "b", title: "B" }, { key: "c", title: "C" }]);
    expect(seen).toEqual([{ desk: "build", done: true }, { desk: "build", done: true, from: 1 }, { desk: "build", done: true, from: 1 }]);
  });
});
