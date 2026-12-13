import { describe, expect, it } from "vitest";
import themes from "../harness/aoe-themes.json";
import { applyTheme, openBridge } from "./bridge";
import type { Theme } from "./types";

const THEMES = themes as unknown as Record<"dark" | "light", Theme & { cssVars: Record<string, string> }>;

describe("applyTheme", () => {
  it("paints the dashboard's cssVars and appearance on <html>", () => {
    const root = document.createElement("html");
    applyTheme(THEMES.light, root);
    expect(root.style.getPropertyValue("--color-surface-950")).toBe(THEMES.light.cssVars["--color-surface-950"]);
    expect(root.style.getPropertyValue("--term-bg")).toBe(THEMES.light.cssVars["--term-bg"]);
    expect(root.dataset.themeAppearance).toBe("light");
    expect(root.style.colorScheme).toBe("light");
  });
  it("ignores names that are not custom properties", () => {
    const root = document.createElement("html");
    applyTheme({ appearance: "dark", cssVars: { "color": "red", "--ok": "1px" } }, root);
    expect(root.style.getPropertyValue("color")).toBe("");
    expect(root.style.getPropertyValue("--ok")).toBe("1px");
  });
});

describe("openBridge", () => {
  it("adopts the channel desk.html's head opened, with what arrived before the bundle", async () => {
    const { port1, port2 } = new MessageChannel();
    const ev = (data: unknown) => ({ data }) as MessageEvent;
    const queue = [ev({ aoeBridge: 1, id: 1, result: null }), ev({ aoeBridge: 1, event: "theme", data: THEMES.light })];
    const sent: unknown[] = [];
    const target = { postMessage: (m: unknown) => sent.push(m) } as unknown as Window;
    const bridge = openBridge(target, "n", { port: port1, queue });
    await bridge.ready;
    expect(sent).toEqual([]);
    expect(queue).toEqual([]);
    const seen: string[] = [];
    bridge.subscribe((event) => seen.push(event));
    expect(seen).toEqual(["theme"]);
    const next = new Promise<{ id: number; method: string }>((resolve) => (port2.onmessage = (e) => resolve(e.data)));
    void bridge.call("sessions.list");
    expect(await next).toMatchObject({ id: 2, method: "sessions.list" });
    port1.close();
    port2.close();
  });
});
