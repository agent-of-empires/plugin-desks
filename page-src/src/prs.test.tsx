import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { deskPayload, FULL, PLUGIN, PRS_ORDER, uiBody } from "../harness/fixtures";
import App from "./App";
import type { Bridge } from "./bridge";
import { createDeskStore } from "./store";
import type { Payload } from "./types";

function fakeBridge(payload: Payload) {
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      if (method === "plugins.uiState") return uiBody({ build: payload }) as T;
      if (method === "action" && p?.method === "focus") {
        const key = (p.params as { key: string }).key;
        payload.focus = FULL[key] ? structuredClone(FULL[key]) : null;
        payload.ctx = { ...payload.ctx, rev: (payload.ctx?.rev || 0) + 1 };
      }
      return null as T;
    },
    subscribe(l) {
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "build", link: null });
      return () => {};
    },
  };
  return bridge;
}

async function openCard(key: string) {
  const store = createDeskStore(fakeBridge(deskPayload(null, 1, "idle", PRS_ORDER)), 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Build desk", level: 1 });
  const row = (await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === key)!;
  await userEvent.setup().click(row);
  const main = within(screen.getByRole("main", { name: "Card" }));
  await main.findByText(FULL[key].title!);
  return main;
}

describe("several PRs on an item", () => {
  it("names the PR the card acts on and lists the item's PRs", async () => {
    const main = await openCard("w15");
    const on = await main.findByRole("region", { name: "Acts on" });
    expect(within(on).getByRole("link", { name: "#81" }).getAttribute("href")).toBe("https://github.com/acme/widgets/pull/81");
    expect(on.textContent).toContain("build/w15-parse into main");
    const list = main.getByRole("region", { name: "Pull requests" });
    expect([...list.querySelectorAll("[data-pr]")].map((x) => x.getAttribute("data-pr"))).toEqual([
      "#80 (build/w15-split)",
      "#81 (build/w15-parse)",
      "#82 (build/w15-docs)",
    ]);
    expect(list.textContent).toContain("Draft · Open");
  });

  it("shows a stack bottom first with each PR's title and description to post", async () => {
    const main = await openCard("w16");
    const on = await main.findByRole("region", { name: "Acts on" });
    expect(within(on).getByText("Acts on, bottom first")).toBeTruthy();
    expect([...on.querySelectorAll("[data-target]")].map((x) => x.getAttribute("data-target"))).toEqual([
      "build/w16-api",
      "build/w16-cli",
      "build/w16-docs",
    ]);
    expect(on.textContent).toContain("into build/w16-api");
    expect(main.getByText("2. build/w16-cli: title")).toBeTruthy();
    expect(main.getByText("feat: grok in the CLI")).toBeTruthy();
    expect(main.getByRole("button", { name: "Open the stack" })).toBeTruthy();
    expect(within(main.getByRole("region", { name: "Pull requests" })).getAllByText("No PR yet").length).toBe(3);
  });

  it("an item with one PR shows neither", async () => {
    const main = await openCard("w5");
    expect(main.queryByRole("region", { name: "Acts on" })).toBeNull();
    expect(main.queryByRole("region", { name: "Pull requests" })).toBeNull();
  });
});
