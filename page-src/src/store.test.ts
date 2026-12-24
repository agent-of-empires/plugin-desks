import { describe, expect, it } from "vitest";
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
    const bridge: Bridge = {
      ready: Promise.resolve(),
      async call<T>(method: string, params?: object): Promise<T> {
        if (method === "plugins.uiState") return uiBody({ build: deskPayload(), review: reviewPayload() }, undefined, "build") as T;
        if (method === "action" && PRESSED.includes((params as { method: string }).method)) {
          return new Promise<T>((_ok, no) => (fail.reject = no));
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
