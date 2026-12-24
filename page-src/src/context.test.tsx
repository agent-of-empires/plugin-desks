import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { deskPayload, FULL, HTML_ORDER, PLUGIN, uiBody } from "../harness/fixtures";
import App from "./App";
import type { Bridge } from "./bridge";
import { createDeskStore } from "./store";
import type { Payload } from "./types";
import { PHONE } from "./usePhone";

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
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: null });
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
  it("sits beside the body and the ask, with about, origin, now and the session's status", async () => {
    const { main } = await openCard("w17");
    const ctx = main.getByRole("region", { name: "Context" });
    const body = main.getByText((_, el) => el?.hasAttribute("data-body") ?? false);
    expect([!!ctx.closest("aside"), !!body.closest("aside")]).toEqual([true, false]);
    expect(ctx.querySelector('[data-ctx="about"]')!.textContent).toContain("caches it for an hour");
    expect(ctx.querySelector('[data-ctx="origin"]')!.textContent).toContain("Your message");
    expect(ctx.querySelector('[data-ctx="now"] mark')!.textContent).toBe("flaky");
    expect(ctx.querySelector("[data-ctx-session]")!.textContent).toBe("Work session sess-w17: Waiting");
    const ask = main.getByRole("region", { name: "Your answer" });
    expect(body.compareDocumentPosition(ask) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("marks an archived session in the context", async () => {
    const original = FULL.w17.context!.sessions;
    FULL.w17.context!.sessions = [
      ...(original || []),
      { id: "sess-old", role: "work", status: "Stopped", state: "archived", archived: true },
    ];
    try {
      const { main } = await openCard("w17");
      const rows = [...main.getByRole("region", { name: "Context" }).querySelectorAll("[data-ctx-session]")];
      expect(rows.map((r) => r.textContent)).toEqual([
        "Work session sess-w17: Waiting",
        "Work session sess-old: Stopped · archived",
      ]);
    } finally {
      FULL.w17.context!.sessions = original;
    }
  });

  it("with no room beside the card it opens from the line under the title, and stays open on that item, as a fold in the body does", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === PHONE, addEventListener: () => {}, removeEventListener: () => {} }));
    const { main, user } = await openCard("w17");
    const shown = () => !!main.queryByRole("region", { name: "Context" });
    expect(shown()).toBe(false);
    await user.click(main.getByRole("button", { name: "Context" }));
    expect(shown()).toBe(true);
    const fold = main.getByText("CI runs, 3 jobs").closest("details")!;
    expect(fold.open).toBe(false);
    await user.click(main.getByText("CI runs, 3 jobs"));
    expect(fold.open).toBe(true);
    // to another card and back: both remembered
    await user.click(main.getByRole("button", { name: "Next card" }));
    await main.findByText(FULL.w18.title!);
    expect(shown()).toBe(false);
    await user.click(main.getByRole("button", { name: "Previous card" }));
    await main.findByText(FULL.w17.title!);
    expect(shown()).toBe(true);
    expect(main.getByText("CI runs, 3 jobs").closest("details")!.open).toBe(true);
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

  it("with nothing else to read it is open, and has no button", async () => {
    const was = FULL.w8;
    FULL.w8 = { ...structuredClone(was), feed: [], context: { about: "The branch is what tells two sessions apart." } };
    try {
      const store = createDeskStore(fakeBridge(deskPayload(null, 1, "idle", ["w8"])), 60_000);
      render(<App store={store} />);
      await userEvent.click((await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === "w8")!);
      const main = within(screen.getByRole("main", { name: "Card" }));
      expect((await main.findByRole("region", { name: "Context" })).textContent).toContain("tells two sessions apart");
      expect(main.queryByRole("button", { name: "Context" })).toBeNull();
    } finally {
      FULL.w8 = was;
    }
  });

  it("keeps the context when only session rows are there", async () => {
    const was = FULL.w8;
    FULL.w8 = {
      ...structuredClone(was),
      feed: [],
      context: { sessions: [{ id: "sess-old", role: "work", status: "Stopped", state: "archived", archived: true }] },
    };
    try {
      const store = createDeskStore(fakeBridge(deskPayload(null, 1, "idle", ["w8"])), 60_000);
      render(<App store={store} />);
      await userEvent.click((await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === "w8")!);
      const main = within(screen.getByRole("main", { name: "Card" }));
      expect((await main.findByRole("region", { name: "Context" })).textContent).toContain(
        "Work session sess-old: Stopped · archived",
      );
    } finally {
      FULL.w8 = was;
    }
  });

  it("an item from before has no context block", async () => {
    const { main } = await openCard("w5");
    expect(main.queryByRole("region", { name: "Context" })).toBeNull();
  });
});
