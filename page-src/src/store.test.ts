import { describe, expect, it } from "vitest";
import { deskPayload, PLUGIN, reviewPayload, uiBody } from "../harness/fixtures";
import type { Bridge } from "./bridge";
import { INSTRUCTIONS } from "./model";
import { createDeskStore } from "./store";

const PRESSED = ["cap.set", "notify.set", "view.set", "desk.set", "instructions.restore"];

describe("a page action that fails after the desk was switched", () => {
  const setters = [
    ["setCap", "cap", (s: ReturnType<typeof createDeskStore>) => s.setCap(3)],
    ["setNotify", "notify", (s: ReturnType<typeof createDeskStore>) => s.setNotify(true)],
    ["setView", "view", (s: ReturnType<typeof createDeskStore>) => s.setView("acp")],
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
