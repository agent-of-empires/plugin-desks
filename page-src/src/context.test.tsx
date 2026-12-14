import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { deskPayload, FULL, HTML_ORDER, PLUGIN, uiBody } from "../harness/fixtures";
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
  const store = createDeskStore(fakeBridge(deskPayload(null, 1, "idle", HTML_ORDER)), 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Build desk", level: 1 });
  const user = userEvent.setup();
  const row = (await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === key)!;
  await user.click(row);
  const main = within(screen.getByRole("main", { name: "Card" }));
  await main.findByText(FULL[key].title!);
  return { main, user, row };
}

describe("the item's context", () => {
  it("sits above the ask, open, with about, origin, now, the session's status and the last three updates", async () => {
    const { main } = await openCard("w17");
    const ctx = main.getByRole("region", { name: "Context" });
    const body = main.getByText((_, el) => el?.hasAttribute("data-body") ?? false);
    expect(ctx.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(ctx.querySelector("details")!.open).toBe(true);
    expect(ctx.querySelector('[data-ctx="about"]')!.textContent).toContain("caches it for an hour");
    expect(ctx.querySelector('[data-ctx="origin"]')!.textContent).toContain("Your New work");
    expect(ctx.querySelector('[data-ctx="now"] mark')!.textContent).toBe("flaky");
    expect(ctx.querySelector("[data-ctx-session]")!.textContent).toBe("Work session sess-w17: Waiting");
    expect([...ctx.querySelectorAll("[data-ctx-update] span")].map((x) => x.textContent)).toEqual([
      "Asked whether to retry the flaky test or skip it.",
      "CI: test_update_twice failed once, passed on rerun.",
      "Pushed the cache; 212 tests pass.",
    ]);
  });

  it("folds and stays folded on that item, and its fold in the body keeps its own state", async () => {
    const { main, user } = await openCard("w17");
    const ctx = main.getByRole("region", { name: "Context" });
    await user.click(within(ctx).getByText("Context"));
    expect(ctx.querySelector("details")!.open).toBe(false);
    const fold = main.getByText("CI runs, 3 jobs").closest("details")!;
    expect(fold.open).toBe(false);
    await user.click(main.getByText("CI runs, 3 jobs"));
    expect(fold.open).toBe(true);
    // to another card and back: both remembered
    await user.click((await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === "w18")!);
    await main.findByText(FULL.w18.title!);
    await user.click((await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === "w17")!);
    await main.findByText(FULL.w17.title!);
    expect(main.getByRole("region", { name: "Context" }).querySelector("details")!.open).toBe(false);
    expect(main.getByText("CI runs, 3 jobs").closest("details")!.open).toBe(true);
  });

  it("a body with folds shows whole, with no more", async () => {
    const { main } = await openCard("w17");
    expect(FULL.w17.card!.body!.length).toBeGreaterThan(600);
    expect(main.queryByRole("button", { name: "more" })).toBeNull();
    expect(main.getByText("The failing log, 6 lines")).toBeTruthy();
  });

  it("hostile markup in the body and the context adds no control and runs nothing", async () => {
    const { main } = await openCard("w18");
    const article = main.getByRole("article");
    const md = [...article.querySelectorAll("[data-body] .draft-md, [data-context] .draft-md")];
    expect(md.length).toBe(3);
    for (const el of md) {
      expect(el.querySelectorAll("button, input, select, form, iframe, svg, img, script, style, [style], [onclick], [tabindex]")).toHaveLength(0);
    }
    expect(article.querySelector("[data-body]")!.textContent).not.toContain("Merge now");
    expect(main.getAllByRole("button", { name: "Merge" })).toHaveLength(1);
    expect(article.querySelector("[data-context]")!.textContent).not.toContain("alert");
  });

  it("an item from before has no context block", async () => {
    const { main } = await openCard("w5");
    expect(main.queryByRole("region", { name: "Context" })).toBeNull();
  });
});
