import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { deskPayload, FULL, groupedPayload, MEDIA, PANES, parkedPayload, payloadFor, PLUGIN, REVIEW_FULL, reviewPayload, RM, uiBody } from "../harness/fixtures";
import App from "./App";
import type { Bridge, Listener } from "./bridge";
import { age, draftKey, fullOf, repliesLine, unsent } from "./model";
import { DoneToday } from "./components/ui";
import { ASK_MS, createDeskStore, RELOAD_RETRY_MS } from "./store";
import { PHONE, STACK } from "./usePhone";
import { writing } from "./useUnsent";
import type { Choices, DeskRow, Frame, Item, Payload, Tab } from "./types";

const CHOICES: Choices = {
  agents: [{ id: "claude" }, { id: "omp" }, { id: "pi" }],
  models: [{ id: "opus", name: "Opus" }, { id: "sonnet", name: "Sonnet" }],
  gone: {},
  reading: false,
};

type Call = { method: string; params?: Record<string, unknown> };

/** A dashboard stand-in: answers plugins.uiState and action, records what the page sends. */
function fakeBridge(payload: Payload, ctx: Record<string, unknown> = {}) {
  const calls: Call[] = [];
  let listener: Listener | null = null;
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      calls.push({ method, params: p });
      if (method === "plugins.uiState") return uiBody({ build: payload }) as T;
      if (method === "request" && p?.name === "desks.panes") {
        const key = (p.params as { key: string }).key;
        return (PANES[key] || { ok: false, key, error: "No panes for this item." }) as T;
      }
      if (method === "action" && p?.method === "focus") {
        const key = (p.params as { key: string }).key;
        payload.focus = FULL[key] ? structuredClone(FULL[key]) : null;
        payload.ctx = { ...payload.ctx, aside: !!(p.params as { aside?: boolean }).aside };
        if (MEDIA[key]) payload.media = MEDIA[key];
        else delete payload.media;
        if (key === "instructions")
          payload.instructions = {
            text: "## Sessions\n\nAt most three work sessions.",
            custom: true,
            history: [
              { id: 3, at: "2026-12-10T13:00:00Z", by: "orchestrator", kind: "orchestrator", why: "Three sessions, as asked" },
              { id: 2, at: "2026-12-10T12:00:00Z", by: "orchestrator", kind: "orchestrator", why: "First draft" },
            ],
          };
        payload.ctx = { ...payload.ctx, rev: (payload.ctx?.rev || 0) + 1 };
      }
      return null as T;
    },
    subscribe(l) {
      listener = l;
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: null, ...ctx, ...(ctx.link ? { link: `build.${ctx.link}` } : {}) });
      return () => {
        listener = null;
      };
    },
  };
  return { bridge, calls, push: (e: string, d: unknown) => listener?.(e, d) };
}

const main = () => within(screen.getByRole("main", { name: "Card" }));
/** The params of each action sent, each checked to name the build desk and shown without it. */
const sent = (calls: Call[], m: string) =>
  calls
    .filter((c) => c.method === "action" && c.params?.method === m)
    .map((c) => {
      const { desk, ...rest } = c.params!.params as Record<string, unknown>;
      expect(desk).toBe("build");
      if (m === "ask") {
        expect(rest.id).toEqual(expect.any(String));
        delete rest.id; // random
      }
      return rest;
    });

const setup = async (payload: Payload, ctx?: Record<string, unknown>) => {
  const f = fakeBridge(payload, ctx);
  const store = createDeskStore(f.bridge, 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Build desk", level: 1 });
  return { ...f, store, user: userEvent.setup() };
};

const thisDesk = () => within(screen.getByRole("main", { name: "This desk" }));
/** The desk's own page, from its status at the top of the cards. */
const deskPage = async (user: ReturnType<typeof userEvent.setup>) => {
  await user.click(await screen.findByRole("button", { name: /^Desk status/ }));
  return thisDesk();
};
/** The desk's own page, where its orchestrator agent and model are set. */
const settings = deskPage;
const row = (key: string) => screen.getAllByRole("button").find((b) => b.getAttribute("data-key") === key)!;
const needs = () => screen.getByRole("list", { name: "Needs you" });
/** Open an item's card in full. */
const openCard = async (key: string, p = deskPayload(), ctx?: Record<string, unknown>) => {
  const t = await setup(p, { link: key, ...ctx });
  await act(() => t.store.poll());
  await main().findByRole("article");
  return t;
};
const onPhone = () => vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === PHONE, addEventListener: () => {}, removeEventListener: () => {} }));
/** The reply's box, opened where the card starts with a button for it. */
const replyBox = async () => {
  const b = main().queryByRole("button", { name: "Reply" });
  if (b) await userEvent.click(b);
  return main().getByRole("textbox", { name: /^Reply on/ }) as HTMLTextAreaElement;
};
/** The item's context, which starts folded. */
const openContext = () => userEvent.click(main().getByRole("button", { name: "Context" }));
const actionButtons = () => [...document.querySelectorAll<HTMLButtonElement>("main [data-actions] button")];
const option = (q: string, label: string) =>
  main().getByText((_, el) => el?.getAttribute("data-question") === q).querySelector(`[data-option="${label}"] input`) as HTMLInputElement;

describe("a new version of the page", () => {
  const reloads = (calls: Call[]) => calls.filter((c) => c.method === "reload").length;

  it("loads once nothing is half written, and asks once more when it is refused", async () => {
    const t = await openCard("w2");
    const call = t.bridge.call;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const r = await call<T>(method, params);
      if (method === "reload") throw { code: "failed" };
      return r;
    };
    const reply = await replyBox();
    await t.user.type(reply, "Looks");
    act(() => t.push("context", { pageUpdated: true }));
    await t.user.click(document.body);
    await act(() => t.store.poll());
    expect(reloads(t.calls)).toBe(0); // written, and no longer in focus
    await t.user.clear(reply);
    await act(() => t.store.poll());
    expect(reloads(t.calls)).toBe(0); // about to write
    const now = vi.spyOn(Date, "now");
    try {
      const at = Date.now();
      for (const [wait, n] of [[0, 1], [RELOAD_RETRY_MS - 1000, 1], [RELOAD_RETRY_MS + 1000, 2], [9 * RELOAD_RETRY_MS, 2]]) {
        reply.blur();
        now.mockReturnValue(at + wait);
        await act(() => t.store.poll());
        expect(reloads(t.calls)).toBe(n);
      }
    } finally {
      now.mockRestore();
    }
  });

  it("sends a clicked answer first, and takes nothing more once it has asked", async () => {
    const root = document.body.appendChild(Object.assign(document.createElement("div"), { id: "root" }));
    const t = await openCard("w2");
    (await replyBox()).focus();
    act(() => t.push("context", { pageUpdated: true }));
    await t.user.click(main().getByRole("button", { name: "Approve plan" }));
    await act(() => t.store.poll());
    expect(sent(t.calls, "answer")).toHaveLength(1);
    expect([reloads(t.calls), root.hasAttribute("inert")]).toEqual([0, false]); // on its way
    act(() => t.store.dispatch({ type: "busy", key: "w2", busy: null }));
    await act(() => t.store.poll());
    expect([reloads(t.calls), root.hasAttribute("inert")]).toEqual([1, true]);
    root.remove();
  });

  it("waits for a question put away with Cancel", async () => {
    const t = await openCard("w2");
    const ask = () => t.user.click(main().getByRole("button", { name: "Ask about this card" }));
    const question = () => main().getByRole("textbox", { name: /^Your question about/ });
    await ask();
    await t.user.type(question(), "Why?");
    await t.user.click(main().getByRole("button", { name: "Cancel" }));
    act(() => t.push("context", { pageUpdated: true }));
    await act(() => t.store.poll());
    expect(reloads(t.calls)).toBe(0);
    await ask();
    await t.user.clear(question());
    act(() => (document.activeElement as HTMLElement).blur());
    await act(() => t.store.poll());
    expect(reloads(t.calls)).toBe(1);
  });

  it("is nothing to ask for on an aoe that does not tell", async () => {
    const t = await setup(deskPayload());
    act(() => t.push("context", { readOnly: false }));
    await act(() => t.store.poll());
    expect(reloads(t.calls)).toBe(0);
  });
});

describe("the desk", () => {
  it("titles the page from the desk schema and opens the first that needs you", async () => {
    const t = await setup(deskPayload());
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
    expect(sent(t.calls, "focus")).toContainEqual({ key: "w1" });
  });

  it("groups the list: Needs you, In progress with the stage on each row, Done folded", async () => {
    await setup(deskPayload());
    expect(within(needs()).getAllByRole("button")).toHaveLength(5);
    const wait = within(screen.getByRole("region", { name: "In progress" }));
    expect(wait.queryAllByRole("group")).toEqual([]);
    expect(row("w8").querySelector("[data-job-status]")!.textContent).toMatch(/^Build · /);
    expect(row("w8").querySelector('[data-dot="works"]')).toBeTruthy();
    const done = screen.getByRole("region", { name: "Done" });
    expect(within(done).getByRole("button", { name: /Done/ }).getAttribute("aria-expanded")).toBe("false");
  });

  it("what an older worker says was done today, titles alone, is a count", () => {
    render(<DoneToday done={{ n: 1 }} open={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "1 done today" }));
    expect(screen.getByText("+1 more on the desk")).toBeTruthy();
  });

  it("a message to the desk has a speech bubble and where its answer is, in place of its stage", async () => {
    const p = deskPayload();
    const at = new Date(Date.now() - 3 * 60_000).toISOString();
    p.items = p.items!.map((it) => (it.key === "w8" ? { ...it, num: undefined, stage: "asked", lastAnswer: undefined, message: { status: "You asked · answering", at }, asks: { text: "DONE-LOOKUP", session: "s1" } } : it)); // DONE- is for the orchestrator
    await setup(p);
    expect(row("w8").querySelector("[data-you]")).toBeTruthy();
    expect(row("w8").querySelector("[data-job-status]")!.textContent).toBe("You asked · answering · 3m");
  });

  it("what was done today stays when the last work ends, and a number of no known repository keeps the names of the others", async () => {
    const p = deskPayload();
    p.items = p.items!.filter((it) => it.group !== "wait");
    const t = await setup(p);
    const call = t.bridge.call;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const r = structuredClone(await call<T>(method, params));
      if (method === "plugins.uiState") Object.assign((r as ReturnType<typeof uiBody>).entries[1].payload, { progress: { build: { done: { n: 1, rows: [{ key: "w11", title: "Plan" }] } } } });
      return r;
    };
    await act(() => t.store.poll());
    expect(screen.queryByRole("region", { name: "In progress" })).toBeNull();
    expect(screen.getByRole("button", { name: /^Done/ }).textContent).toContain("1 today");
    expect(row("w1").textContent).not.toContain("widgets#");
    p.items = p.items!.filter((it) => it.group !== "done"); // the worker had no room for them
    p.omitted = 1;
    p.ctx = { ...p.ctx, rev: 98 };
    await act(() => t.store.poll());
    expect(screen.getByRole("button", { name: /^Done/ }).textContent).toBe("Done· 1 today");
    delete p.items.find((it) => it.num && it.key !== "w1")!.repo;
    p.ctx = { ...p.ctx, rev: 99 };
    await act(() => t.store.poll());
    expect(row("w1").textContent).toContain("widgets#");
  });

  it("keeps the omitted Done list open and refreshed when focus moves between two Done cards", async () => {
    const p = deskPayload();
    const all = p.items!;
    const done = (key: string) => structuredClone(all.find((it) => it.key === key)!);
    p.items = [...all.filter((it) => it.group !== "done"), done("w12")];
    p.omitted = 1;
    p.omittedDone = 1;
    const t = await setup(p);
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const call = t.bridge.call;
    const omitted = (key: string) => ({ key, title: FULL[key].title, result: FULL[key].result, closedAt: FULL[key].closedAt });
    let reads = 0;
    let shownKey = "w12";
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const q = (params as { params?: { done?: boolean; link?: string } } | undefined)?.params;
      if (method === "plugins.uiState") {
        const body = await call<T>(method, params);
        shownKey = p.focus?.key === "w11" ? "w11" : "w12";
        const frame = (body as { entries: { payload: { bodies: Record<string, Payload> } }[] }).entries[1].payload;
        frame.bodies.build = { ...p, items: [...all.filter((it) => it.group !== "done"), done(shownKey)] };
        return body;
      }
      if (method === "request" && q?.done) {
        reads++;
        return { rows: [omitted(shownKey === "w12" ? "w11" : "w12")], more: false } as T;
      }
      if (method === "request" && q?.link) return { key: q.link.split(".").pop() } as T;
      return call<T>(method, params);
    };
    await t.user.click(screen.getByRole("button", { name: "Show 1 more" }));
    const more = () => within(screen.getByRole("list", { name: "More done" }));
    const bRow = await more().findByRole("button", { name: new RegExp(FULL.w11.title!.slice(0, 12)) });
    await t.user.click(bRow);
    await waitFor(() => expect(sent(t.calls, "focus")).toContainEqual({ key: "w11" }));
    await act(() => t.store.poll());
    await waitFor(() => expect(screen.getByRole("button", { name: "Hide 1 more" }).getAttribute("aria-expanded")).toBe("true"));
    await waitFor(() => expect(more().getByRole("button", { name: new RegExp(FULL.w12.title!.slice(0, 12)) })).toBeTruthy());
    expect(reads).toBeGreaterThan(1);
    expect(screen.queryByText("None left.")).toBeNull();
  });

  it("does not cache omitted Done rows from another page's payload and retries until they match its revision", async () => {
    const p = deskPayload();
    const all = p.items!;
    const done = (key: string) => structuredClone(all.find((it) => it.key === key)!);
    // page 1 shows focused A (w12) with B (w11) as the one omitted Done card
    p.items = [...all.filter((it) => it.group !== "done"), done("w12")];
    p.omitted = 1;
    p.omittedDone = 1;
    p.omittedDoneRev = "rev-a";
    const t = await setup(p);
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const call = t.bridge.call;
    const omitted = (key: string) => ({ key, title: FULL[key].title, result: FULL[key].result, closedAt: FULL[key].closedAt });
    const more = () => within(screen.getByRole("list", { name: "More done" }));
    // the worker's shared payload starts where page 1 is: A focused, B omitted
    let workerRows = [omitted("w11")];
    let workerRev = "rev-a";
    let reads = 0;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const q = (params as { params?: { done?: boolean; link?: string } } | undefined)?.params;
      if (method === "request" && q?.done) {
        reads++;
        return { rows: workerRows, more: false, rev: workerRev } as T;
      }
      if (method === "request" && q?.link) return { key: q.link.split(".").pop() } as T;
      return call<T>(method, params);
    };
    // page 2 focuses B (w11): the worker's latest payload now omits A instead
    workerRows = [omitted("w12")];
    workerRev = "rev-b";
    await t.user.click(screen.getByRole("button", { name: "Show 1 more" }));
    await waitFor(() => expect(reads).toBeGreaterThan(0));
    // page 2 focuses A again before page 1 polls: the stale poll has the same keys, count and revision
    workerRows = [omitted("w11")];
    workerRev = "rev-a";
    await act(() => t.store.poll());
    await waitFor(() => expect(more().getByRole("button", { name: new RegExp(FULL.w11.title!.slice(0, 12)) })).toBeTruthy());
    expect(reads).toBeGreaterThan(1);
    expect(more().queryByText("None left.")).toBeNull();
    expect(more().queryByRole("button", { name: new RegExp(FULL.w12.title!.slice(0, 12)) })).toBeNull();
  });

  it("refreshes the omitted Done list when a card moves between Queued and Done", async () => {
    const p = groupedPayload();
    const all = p.items!;
    const w42Row = structuredClone(all.find((it) => it.key === "w42")!);
    p.items = all.filter((it) => it.key !== "w11"); // Done w11 is omitted, queued w42 is visible
    p.omitted = 1;
    p.omittedDone = 1;
    const t = await setup(p);
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const call = t.bridge.call;
    const omitted = (key: string) => ({ key, title: FULL[key].title, result: FULL[key].result, closedAt: FULL[key].closedAt });
    let phase = 1;
    let reads = 0;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const q = (params as { params?: { done?: boolean } } | undefined)?.params;
      if (method === "request" && q?.done) {
        reads++;
        return { rows: [omitted(phase === 1 ? "w11" : "w42")], more: false } as T;
      }
      const body = await call<T>(method, params);
      if (method === "plugins.uiState" && phase === 2) {
        const frame = (body as { entries: { payload: { bodies: Record<string, Payload> } }[] }).entries[1].payload;
        frame.bodies.build = { ...p };
      }
      return body;
    };
    await t.user.click(screen.getByRole("button", { name: "Show 1 more" }));
    const more = () => within(screen.getByRole("list", { name: "More done" }));
    await more().findByRole("button", { name: new RegExp(FULL.w11.title!.slice(0, 12)) });
    // between polls, w11 is reopened into Queued and the visible queued w42 finishes
    const reopened = structuredClone(w42Row);
    Object.assign(reopened, { key: "w11", title: FULL.w11.title, stage: "queued", state: "active", group: "queued" });
    p.items = [...p.items.filter((it) => it.key !== "w42"), reopened];
    p.ctx = { ...p.ctx, rev: 90 };
    phase = 2;
    await act(() => t.store.poll());
    await waitFor(() => expect(more().getByRole("button", { name: new RegExp(FULL.w42.title!.slice(0, 12)) })).toBeTruthy());
    expect(reads).toBeGreaterThan(1);
    expect(more().queryByText("None left.")).toBeNull();
  });

  it("refreshes an omitted Done card's new result without collapsing the list", async () => {
    const p = deskPayload();
    const all = p.items!;
    const done = (key: string) => structuredClone(all.find((it) => it.key === key)!);
    p.items = [...all.filter((it) => it.group !== "done"), done("w12")];
    p.omitted = 1;
    p.omittedDone = 1;
    p.omittedDoneRev = "rev-1";
    const t = await setup(p);
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const call = t.bridge.call;
    let result = "First result";
    let reads = 0;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const q = (params as { params?: { done?: boolean } } | undefined)?.params;
      if (method === "request" && q?.done) {
        reads++;
        return { rows: [{ key: "w11", title: FULL.w11.title, result }], more: false, rev: p.omittedDoneRev } as T;
      }
      const body = await call<T>(method, params);
      if (method === "plugins.uiState") {
        const frame = (body as { entries: { payload: { bodies: Record<string, Payload> } }[] }).entries[1].payload;
        frame.bodies.build = { ...p };
      }
      return body;
    };
    await t.user.click(screen.getByRole("button", { name: "Show 1 more" }));
    const more = () => within(screen.getByRole("list", { name: "More done" }));
    expect(await more().findByText("First result")).toBeTruthy();
    const before = reads;
    result = "Second result";
    p.omittedDoneRev = "rev-2";
    p.ctx = { ...p.ctx, rev: 90 };
    await act(() => t.store.poll());
    await waitFor(() => expect(more().getByText("Second result")).toBeTruthy());
    expect(reads).toBeGreaterThan(before);
    expect(screen.getByRole("button", { name: "Hide 1 more" }).getAttribute("aria-expanded")).toBe("true");
  });

  it("shows loading, not None left, while a focus-change refresh is pending", async () => {
    const p = deskPayload();
    const all = p.items!;
    const done = (key: string) => structuredClone(all.find((it) => it.key === key)!);
    p.items = [...all.filter((it) => it.group !== "done"), done("w12")];
    p.omitted = 1;
    p.omittedDone = 1;
    const t = await setup(p);
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const call = t.bridge.call;
    const omitted = (key: string) => ({ key, title: FULL[key].title, result: FULL[key].result, closedAt: FULL[key].closedAt });
    let reads = 0;
    let release: (() => void) | null = null;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const q = (params as { params?: { done?: boolean; link?: string } } | undefined)?.params;
      if (method === "plugins.uiState") {
        const body = await call<T>(method, params);
        const shown = p.focus?.key === "w11" ? "w11" : "w12";
        const frame = (body as { entries: { payload: { bodies: Record<string, Payload> } }[] }).entries[1].payload;
        frame.bodies.build = { ...p, items: [...all.filter((it) => it.group !== "done"), done(shown)] };
        return body;
      }
      if (method === "request" && q?.done) {
        reads++;
        if (reads === 1) return { rows: [omitted("w11")], more: false } as T;
        await new Promise<void>((resolve) => {
          release = resolve;
        });
        return { rows: [omitted(p.focus?.key === "w11" ? "w12" : "w11")], more: false } as T;
      }
      if (method === "request" && q?.link) return { key: q.link.split(".").pop() } as T;
      return call<T>(method, params);
    };
    await t.user.click(screen.getByRole("button", { name: "Show 1 more" }));
    const more = () => within(screen.getByRole("list", { name: "More done" }));
    const bRow = await more().findByRole("button", { name: new RegExp(FULL.w11.title!.slice(0, 12)) });
    await t.user.click(bRow);
    await waitFor(() => expect(sent(t.calls, "focus")).toContainEqual({ key: "w11" }));
    await act(() => t.store.poll());
    await waitFor(() => expect(reads).toBeGreaterThan(1));
    await waitFor(() => expect(more().getByText("Loading…")).toBeTruthy());
    expect(screen.queryByText("None left.")).toBeNull();
    await act(async () => {
      release?.();
    });
    await waitFor(() => expect(more().getByRole("button", { name: new RegExp(FULL.w12.title!.slice(0, 12)) })).toBeTruthy());
    expect(more().queryByText("Loading…")).toBeNull();
  });

  it("the Done section counts the cards the worker left out, lists them on a click, and opens one", async () => {
    const p = deskPayload();
    p.items = p.items!.filter((it) => it.group !== "done");
    p.omitted = 1;
    p.omittedDone = 1;
    const t = await setup(p);
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const call = t.bridge.call;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const q = (params as { params?: { done?: boolean; link?: string } } | undefined)?.params;
      if (method === "request" && q?.done) return { rows: [{ key: "w12", title: FULL.w12.title, result: "Dropped: out of scope.", closedAt: "2026-12-10T12:00:00Z" }] } as T;
      if (method === "request" && q?.link) return { key: "w12" } as T;
      return call<T>(method, params);
    };
    await t.user.click(screen.getByRole("button", { name: "Show 1 more" }));
    const old = await screen.findByRole("button", { name: new RegExp(FULL.w12.title!.slice(0, 12)) });
    expect(old.textContent).toContain("Dropped: out of scope.");
    await t.user.click(old);
    await waitFor(() => expect(sent(t.calls, "focus")).toContainEqual({ key: "w12" }));
  });

  it("says when a card is outdated and still takes the answer", async () => {
    FULL.w31.card!.outdated = true;
    try {
      const t = await openCard("w31", parkedPayload("w31"));
      expect(main().getByText(/^Outdated: the PR got new commits/)).toBeTruthy();
      await t.user.click(main().getByRole("button", { name: "Unpark" }));
      expect(sent(t.calls, "answer")).toMatchObject([{ key: "w31", button: "Unpark" }]);
    } finally {
      delete FULL.w31.card!.outdated;
    }
  });

  it("says when the session rewrote a card's drafts", async () => {
    FULL.w31.card!.rewritten = true;
    try {
      await openCard("w31", parkedPayload("w31"));
      expect(main().getByText(/^The session changed or removed its drafts after this card/)).toBeTruthy();
    } finally {
      delete FULL.w31.card!.rewritten;
    }
  });

  it("what an item's session asks shows on its row in place of the note, and on its card", async () => {
    FULL.w31.asks = { text: "QUESTION: rebase on main or keep the base?", session: "s31", at: "2026-12-10T13:55:00Z" };
    FULL.w31.line = { of: "asks", text: "Asks: QUESTION: rebase on main or keep the base?" };
    try {
      await openCard("w31", parkedPayload("w31"));
      expect(row("w31").textContent).toContain("Asks: QUESTION: rebase on main or keep the base?");
      expect(row("w31").textContent).not.toContain("A card is still open.");
      expect(main().getByText((_, el) => el?.hasAttribute("data-asks") ?? false).textContent).toMatch(/^Its session asks \(.+\): QUESTION: rebase/);
    } finally {
      delete FULL.w31.line;
      delete FULL.w31.asks;
    }
  });

  it("parks an item in its own group, folded, and keeps an open card in Needs you", async () => {
    const t = await setup(parkedPayload("w31"), { link: "w31" });
    await act(() => t.store.poll());
    expect(within(needs()).getByText(FULL.w31.title!)).toBeTruthy();
    const park = screen.getByRole("region", { name: "Parked" });
    expect(within(park).getByRole("button", { name: /Parked/ }).getAttribute("aria-expanded")).toBe("false");
    expect(within(screen.getByRole("region", { name: "In progress" })).queryByText(FULL.w30.title!)).toBeNull();
    expect(main().getByText("PR #141 · The desk: make the changes robin asked for")).toBeTruthy();
    await t.user.click(within(park).getByRole("button", { name: /Parked/ }));
    expect(sent(t.calls, "folds.set")).toEqual([{ folded: { park: false } }]);
    expect(within(park).getByText(FULL.w30.title!)).toBeTruthy();
  });

  it("Waiting and Queued have their own counts, start folded, and stay as the maintainer leaves them", async () => {
    const t = await setup(groupedPayload());
    const heads = () => ["In progress", "Waiting", "Queued", "Parked"].map((name) => {
      const b = within(screen.getByRole("region", { name })).getAllByRole("button")[0];
      return [b.textContent, b.getAttribute("aria-expanded")];
    });
    expect(heads()).toEqual([["In progress2", "true"], ["Waiting2", "false"], ["Queued1", "false"], ["Parked1", "false"]]);
    await t.user.click(screen.getByRole("button", { name: /^Waiting/ }));
    expect(sent(t.calls, "folds.set")).toEqual([{ folded: { waiting: false } }]);
    expect(within(screen.getByRole("region", { name: "Waiting" })).getByText(FULL.w40.title!)).toBeTruthy();
    await act(() => t.store.poll());
    expect(heads()[1]).toEqual(["Waiting2", "true"]);
  });

  it("the home has a parked item under Set aside", async () => {
    const p = parkedPayload(null);
    p.items = p.items!.filter((it) => it.key === "w30");
    await setup(p);
    const home = within(screen.getByRole("main", { name: "Desk home" }));
    expect(within(home.getByRole("region", { name: "Set aside" })).getByText("Parked")).toBeTruthy();
    expect(home.queryByText(/Nothing here yet/)).toBeNull();
  });

  it("a row: ref, title, stage, author and note; Sent for an answer not read yet", async () => {
    const p = deskPayload();
    const more: Record<string, Partial<Item>> = {
      w3: { due: { what: "Starts", at: new Date(Date.now() - 3 * 3600_000).toISOString(), late: true } },
      w5: { holdMs: 60_000, lastAnswer: undefined },
      w8: { repo: "acme/left" },
    };
    p.items = p.items!.map((it) => ({ ...it, ...more[it.key] }));
    await setup(p);
    expect(row("w3").textContent).toContain("3h late");
    const w2 = within(row("w2"));
    expect(w2.getByText("widgets#52")).toBeTruthy();
    expect(w2.getByText("Plan · grace")).toBeTruthy();
    expect(row("w2").textContent).toContain(FULL.w2.note!);
    expect(row("w4").textContent).toMatch(/Sent .+ ago: Merge$/);
    expect(row("w5").textContent).toMatch(/Sending$/); // held, and the worker had no room for the answer
    expect(row("w8").textContent).toContain("left#70"); // of more than one repository
    expect(row("w9").textContent).toContain("w9");
    expect(row("w2").textContent).not.toContain("Sent");
    expect(within(row("w6")).getByText("w6")).toBeTruthy();
  });

  it("a row shows the last answer and when it was given, also after it was read, and before it what matters now", async () => {
    const p = deskPayload();
    p.items = p.items!.map((it) => (it.key === "w8" ? { ...it, waits: { for: "the CI run", since: "2026-12-10T12:00:00Z", old: true }, line: { of: "waits", text: "Waits for the CI run", at: "2026-12-10T12:00:00Z" } } : it));
    await setup(p);
    expect(row("w4").textContent).toMatch(/Sent .+ ago: Merge$/); // answer not read yet
    // since when is once in it, in a part of its own that a narrow row doesn't cut, and before the answer, which has its own
    expect(row("w8").textContent).toMatch(/Waits for the CI run · \w+ · Answered .+ ago: Approve plan$/);
    expect(row("w8").querySelector("[data-job-status] > span:nth-child(2)")!.textContent).toBe(` · ${age("2026-12-10T12:00:00Z")}`);
    expect([...row("w8").querySelectorAll("[data-job-status] > span")].map((x) => x.className.includes("text-status-warning"))).toEqual([true, true, false]);
  });

  it("a row has its status line once: no typed stage beside a fact, and since when for each that has it", async () => {
    const p = deskPayload();
    const at = new Date(Date.now() - 180_000).toISOString();
    const lines: Record<string, Partial<Item>> = {
      w1: { line: { of: "card", text: "Push the branch now?" } },
      w9: { line: { of: "session", text: "Session working", at } },
      w8: { line: { of: "pr", text: "PR #70 · The desk: fix CI" }, lastAnswer: undefined },
      w10: { line: { of: "waits", text: "Waits for dana's review", at }, waits: { for: "dana's review", since: at }, message: { status: "You asked · answering", at }, lastAnswer: undefined },
    };
    p.items = p.items!.map((it) => ({ ...it, author: undefined, ...lines[it.key] }));
    await setup(p);
    expect(row("w1").textContent).toContain("Push the branch now?");
    expect(row("w1").textContent).not.toContain("Build");
    const said = ["w9", "w8", "w10"].map((key) => row(key).querySelector("[data-job-status]")!.textContent);
    expect(said).toEqual(["Session working · 3m", "PR #70 · The desk: fix CI", "Waits for dana's review · 3m"]);
    expect(row("w10").querySelector("[data-you]")).not.toBeNull(); // still the maintainer's message
  });

  it("the list has no desk-wide conversation: messages go on an item", async () => {
    await setup(deskPayload());
    const nav = screen.getByRole("navigation", { name: "Cards" });
    expect(screen.queryByRole("region", { name: "Desk conversation" })).toBeNull();
    expect(within(nav).queryByRole("textbox")).toBeNull();
    expect(screen.queryByRole("textbox", { name: "Message the orchestrator" })).toBeNull();
  });

  it("warnings: the banner keeps what needs you, a badge holds what passes by itself", async () => {
    const t = await setup(payloadFor("warnings"));
    const w = within(screen.getByRole("region", { name: "Warnings" }));
    const items = w.getAllByRole("listitem").map((x) => x.textContent || "");
    expect(items).toHaveLength(1);
    expect(items[0]).toMatch(/Orchestrator stopped: create_failed/);
    expect(screen.queryByText(/no new work sessions/)).toBeNull();
    await t.user.click(screen.getByRole("button", { name: "2 disks low. Details" }));
    const details = thisDesk();
    expect(details.getByText("Disk low: 12 GB free, no new work sessions")).toBeTruthy();
    expect(details.getByText("Sandbox disk low: 9 GB free, no new sandboxed work sessions")).toBeTruthy();
    expect(details.getByText(/the disk of Docker's virtual machine.*under 15 GB free there\. The Mac itself may still have room/)).toBeTruthy();
    // the reason and Retry are once on the screen
    expect(screen.queryByRole("region", { name: "Warnings" })).toBeNull();
    await t.user.click(screen.getByRole("button", { name: "Retry" }));
    expect(sent(t.calls, "orch.retry")).toEqual([{}]);
  });

  it("Retry in the banner is for the open desk", async () => {
    const t = await setup(payloadFor("warnings"));
    await t.user.click(within(screen.getByRole("region", { name: "Warnings" })).getByRole("button", { name: "Retry" }));
    expect(t.calls.filter((c) => c.method === "action").map((c) => c.params).filter((x) => (x as { method: string }).method === "orch.retry")).toEqual([
      { method: "orch.retry", params: { desk: "build" } },
    ]);
  });

  it("an empty desk opens on the home, calm", async () => {
    await setup(payloadFor("empty"));
    const home = within(screen.getByRole("main", { name: "Desk home" }));
    expect(screen.getByText("Nothing needs you")).toBeTruthy();
    expect(home.getByText(/Ask the orchestrator for new work/)).toBeTruthy();
  });

  it("the home beside the list says what happened last and what ended, and opens its item", async () => {
    const p = payloadFor("quiet");
    const t = await setup(p);
    const home = within(screen.getByRole("main", { name: "Desk home" }));
    const latest = within(home.getByRole("region", { name: "Latest" })).getAllByRole("button");
    expect(latest.map((b) => b.getAttribute("aria-label"))).toEqual(p.latest!.map((x) => expect.stringContaining(x.text)));
    expect(home.getByRole("region", { name: "Ended lately" })).toBeTruthy();
    expect(home.queryByRole("region", { name: "In progress" })).toBeNull(); // the list has it
    await t.user.click(latest[0]);
    expect(await main().findByText(FULL[p.latest![0].key].title!)).toBeTruthy();
  });

  it("beside a session the open card leaves the list one line, until All cards is pressed or the next card opens", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === STACK, addEventListener: () => {}, removeEventListener: () => {} }));
    Element.prototype.scrollIntoView = () => {};
    try {
      const p = deskPayload();
      const t = await setup(p);
      const list = () => screen.queryByRole("navigation", { name: "Cards" });
      expect(list()).toBeTruthy();
      act(() => t.push("selection", { sessionId: p.orch!.session }));
      expect(list()).toBeNull();
      for (const k of ["w1", "w2"]) {
        await t.user.click(screen.getByRole("button", { name: "All cards" }));
        await t.user.click(row(k));
        expect(list()).toBeNull();
      }
      await t.user.click(within(document.querySelector<HTMLElement>("[data-list-line]")!).getByRole("button", { name: "Previous card" }));
      expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
      // left with the arrow keys, the card is no longer the one All cards was pressed on
      await t.user.click(screen.getByRole("button", { name: "All cards" }));
      await t.user.keyboard("{ArrowDown}");
      expect(await main().findByText(FULL.w2.title!)).toBeTruthy();
      await t.user.click(within(document.querySelector<HTMLElement>("[data-list-line]")!).getByRole("button", { name: "Previous card" }));
      expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
      expect(list()).toBeNull();
      act(() => t.push("selection", { sessionId: null }));
      expect(list()).toBeTruthy();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a desk with no instructions offers set up with the orchestrator", async () => {
    const t = await setup(payloadFor("setup"));
    await t.user.click(within(screen.getByRole("main", { name: "Desk setup" })).getByRole("button", { name: "Answer questions" }));
    expect(t.calls).toContainEqual({ method: "openSession", params: { id: "orch-2" } });
    await t.user.click(screen.getByRole("button", { name: "Desk settings" }));
    expect(screen.getByRole("main", { name: "This desk" })).toBeTruthy();
  });

  it("a desk with cards and no instructions has the setup over them, and their links open them", async () => {
    const p = deskPayload();
    p.ctx = { ...p.ctx!, setup: true, step: payloadFor("failed").ctx!.step, holds: [31, 2] }; // more than its items: a full page leaves some out
    const { user } = await setup(structuredClone(p));
    await user.click(row("home"));
    await user.click(within(screen.getByRole("main", { name: "Desk home" })).getByRole("button", { name: "Remove desk…" }));
    expect(screen.getByText(/Its 31 open cards wait with it. Its 2 work sessions keep/)).toBeTruthy();
    cleanup();
    await setup(p, { link: "w2" });
    expect(screen.getByRole("main", { name: "Card" })).toBeTruthy();
  });

  it("Instructions: the text, History and Restore", async () => {
    const t = await setup(deskPayload());
    await t.user.click((await deskPage(t.user)).getByRole("button", { name: "Instructions" }));
    expect(sent(t.calls, "focus")).toContainEqual({ key: "instructions", version: null });
    await act(() => t.store.poll());
    const ins = within(screen.getByRole("main", { name: "Instructions" }));
    expect(await ins.findByText("At most three work sessions.")).toBeTruthy();
    await t.user.click(ins.getByRole("button", { name: "History" }));
    await t.user.click(ins.getByText("First draft"));
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "instructions", version: 2 });
    await t.user.click(ins.getByRole("button", { name: "Back to this desk" }));
    await t.user.click(row("w1"));
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
  });

  it("Pause sends desk.pause; folds send folds.set", async () => {
    const t = await setup(deskPayload());
    await t.user.click((await deskPage(t.user)).getByRole("button", { name: "Pause" }));
    expect(sent(t.calls, "desk.pause")).toEqual([{ paused: true }]);
    await t.user.click(within(screen.getByRole("region", { name: "Done" })).getByRole("button", { name: /Done/ }));
    expect(sent(t.calls, "folds.set")).toEqual([{ folded: { done: false } }]);
  });

  it("the notification switch is off at first, sends notify.set and follows the desk", async () => {
    const data = deskPayload();
    const t = await setup(data);
    const box = (await deskPage(t.user)).getByRole("switch", { name: /^Notifications/ }) as HTMLButtonElement;
    expect(box.getAttribute("aria-checked")).toBe("false");
    await t.user.click(box);
    expect(sent(t.calls, "notify.set")).toEqual([{ on: true }]);
    expect([box.getAttribute("aria-checked"), box.disabled]).toEqual(["true", true]);
  });

  type Session = NonNullable<NonNullable<Payload["ctx"]>["orchSession"]>;
  /** The desk's page with its orchestrator's session as given; `again` is a change that was saved elsewhere. */
  const orchestrator = async (is: Partial<Session>, choices: Partial<Choices> = {}) => {
    const claude = { agent: "claude", model: "" };
    const data = deskPayload();
    const put = (x: Partial<Session>) => {
      data.ctx = { ...data.ctx, rev: (data.ctx?.rev || 0) + 1, orchSession: { own: {}, global: claude, now: claude, target: claude, ...x } } as Payload["ctx"];
    };
    put(is);
    const t = await setup(data);
    const call = t.bridge.call;
    const offer = { ...CHOICES, ...choices };
    t.bridge.call = <T,>(method: string, params?: object) => {
      const q = (params as { params?: { choices?: string } } | undefined)?.params;
      return q?.choices ? (t.calls.push({ method: "choices", params: q }), Promise.resolve(structuredClone(offer) as T)) : call<T>(method, params);
    };
    const m = await settings(t.user);
    const line = (name: string) => m.getByRole("button", { name: new RegExp(`^${name}`) }) as HTMLButtonElement;
    const choose = async (name: "Agent" | "Model", what: string) => {
      await t.user.click(line(name));
      await t.user.click(m.getByRole("button", { name: what }));
    };
    const save = async () => {
      await t.user.click(m.getByRole("button", { name: "Save orchestrator session" }));
      return m.queryByRole("button", { name: "Change the session" });
    };
    const again = async (x: Partial<Session>) => {
      put(x);
      await act(() => t.store.poll());
    };
    return { ...t, m, line, choose, save, again, offer };
  };

  it("the orchestrator's agent and model are chosen from aoe's lists and sent after a confirm", async () => {
    const omp = { agent: "omp", model: "opus" };
    const t = await orchestrator({ global: omp, now: omp, target: omp });
    expect([t.line("Agent").textContent, t.line("Model").textContent]).toEqual([expect.stringContaining("Default: omp"), expect.stringContaining("Default: Opus")]);
    await t.choose("Agent", "pi");
    expect(t.m.queryByRole("group", { name: "Orchestrator agents" })).toBeNull();
    expect(document.activeElement).toBe(t.line("Agent"));
    expect(t.line("Model").textContent).toContain("Default: the agent's own"); // the global model goes with the global agent
    await t.choose("Model", "Sonnet");
    const yes = await t.save();
    expect(sent(t.calls, "orch.set")).toEqual([]);
    expect(t.m.getByText(/Switches to pi \/ sonnet at its next idle moment/)).toBeTruthy();
    await t.user.click(yes!);
    expect(sent(t.calls, "orch.set")).toEqual([{ agent: "pi", model: "sonnet", base: {} }]);
    expect(t.line("Agent").disabled).toBe(true);
  });

  it("the models are the chosen agent's, which is asked itself while their list is open", async () => {
    const t = await orchestrator({ own: { agent: "pi", model: "opus" } });
    await t.choose("Agent", "claude");
    await t.user.click(t.line("Model"));
    expect(t.calls.filter((c) => c.method === "choices").map((c) => [c.params!.agent, c.params!.probe])).toEqual([["pi", false], ["claude", false], ["claude", true]]);
    await t.user.click(t.line("Model"));
    await t.choose("Agent", "pi"); // the saved agent again, and its model with it
    expect((t.m.getByRole("button", { name: "Save orchestrator session" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a saved agent and model that aoe does not have any more stay in the list and say so", async () => {
    const t = await orchestrator({ own: { agent: "codex", model: "old" } }, { gone: { codex: { mark: "Not installed", why: "codex is not installed. Choose another agent." } } });
    expect(t.m.getByText("codex is not installed. Choose another agent.")).toBeTruthy();
    expect(t.m.getByText(/^old is not in aoe's list for codex\./)).toBeTruthy();
    await t.user.click(t.line("Agent"));
    expect(t.m.getByRole("button", { name: /^codex ?Not installed$/ }).getAttribute("aria-pressed")).toBe("true");
  });

  it("a list that can't be read is tried again, and takes a typed name meanwhile", async () => {
    const t = await orchestrator({}, { agents: "failed" });
    await t.user.click(t.line("Agent"));
    expect(t.m.getByRole("status").textContent).toContain("The list of agents could not be read.");
    await t.user.click(t.m.getByRole("button", { name: "Other…" }));
    await t.user.keyboard("mine{Enter}");
    expect(t.line("Agent").textContent).toContain("mine");
    await t.user.click(t.line("Agent"));
    t.offer.agents = CHOICES.agents;
    await t.user.click(t.m.getByRole("button", { name: "Try again" }));
    expect(t.calls.filter((c) => c.method === "choices").at(-1)!.params!.again).toBe(true);
    expect(await t.m.findByRole("button", { name: "pi" })).toBeTruthy();
  });

  it("a long list is searched", async () => {
    const t = await orchestrator({}, { models: Array.from({ length: 40 }, (_, i) => ({ id: `m-${i}`, name: `Model ${i}` })) });
    await t.user.click(t.line("Model"));
    expect(t.m.getByText(/^11 more/)).toBeTruthy(); // the default is one of the 30 shown
    await t.user.type(t.m.getByRole("searchbox", { name: "Search models" }), "m-39");
    expect(within(t.m.getByRole("group")).getAllByRole("button").map((b) => b.textContent)).toEqual(["Model 39", "Other…"]);
    await t.user.click(t.line("Agent")); // closes the models, and their search with them
    t.offer.models = CHOICES.models;
    await t.user.click(t.m.getByRole("button", { name: "pi" }));
    await t.user.click(t.line("Model"));
    expect(await t.m.findByRole("button", { name: "Sonnet" })).toBeTruthy();
  });

  it("a name typed under Other… keeps the page from loading a new version until it is used", async () => {
    const t = await orchestrator({});
    await t.user.click(t.line("Model"));
    await t.user.click(t.m.getByRole("button", { name: "Other…" }));
    await t.user.keyboard("mine");
    act(() => (document.activeElement as HTMLElement).blur());
    expect(writing()).toBe(true);
    await t.user.click(t.line("Model"));
    expect(writing()).toBe(false);
  });

  it("a choice stays over a change saved elsewhere, with the values it was made beside, and never gets the model saved for another agent", async () => {
    const t = await orchestrator({ own: { agent: "omp" } });
    await t.choose("Agent", "pi");
    await t.save();
    await t.again({ own: { agent: "claude", model: "opus" } });
    expect(t.m.queryByRole("button", { name: "Change the session" })).toBeNull(); // it was asked about other values
    expect([t.line("Agent").textContent, t.line("Model").textContent]).toEqual([expect.stringContaining("pi"), expect.stringContaining("Default: the agent's own")]);
    await t.user.click((await t.save())!);
    expect(sent(t.calls, "orch.set")).toEqual([{ agent: "pi", model: "", base: { agent: "omp" } }]);
  });

  it("the default chosen again follows a later change elsewhere", async () => {
    const t = await orchestrator({});
    await t.choose("Agent", "pi");
    await t.choose("Agent", "Default: claude");
    await t.again({ own: { agent: "omp" } });
    expect(t.line("Agent").textContent).toContain("omp");
  });

  it("the orchestrator session editor reports that no session is running before a launch", async () => {
    const data = deskPayload();
    data.ctx = {
      ...data.ctx,
      orchSession: {
        own: { agent: "pi" },
        global: { agent: "claude", model: "" },
        running: false,
        now: null,
        target: { agent: "pi", model: "" },
      },
    } as Payload["ctx"];
    const t = await setup(data);
    const m = await settings(t.user);
    expect(m.getByText(/No orchestrator session is running\./)).toBeTruthy();
    expect(m.queryByText(/Now: pi/)).toBeNull();
  });

  it("the orchestrator session editor shows the running backend separately from a pending switch", async () => {
    const data = deskPayload();
    data.ctx = {
      ...data.ctx,
      orchSession: {
        own: { agent: "pi", model: "aoe-free" },
        global: { agent: "omp", model: "omp-big" },
        now: { agent: "omp", model: "omp-big" },
        target: { agent: "pi", model: "aoe-free" },
      },
    } as Payload["ctx"];
    const t = await setup(data);
    const m = await settings(t.user);
    expect(m.getByText(/Now: omp \/ omp-big/)).toBeTruthy();
    expect(m.getByText(/Switches to pi \/ aoe-free at its next idle moment\./)).toBeTruthy();
  });

  it("Ctrl+Enter in the orchestrator session editor does not press the open card's button", async () => {
    const t = await openCard("w2");
    const m = await settings(t.user);
    m.getByRole("button", { name: /^Agent/ }).focus();
    await t.user.keyboard("{Control>}{Enter}{/Control}");
    expect(sent(t.calls, "answer")).toEqual([]);
  });

  it("the orchestrator session control is not offered while the desk is being set up", async () => {
    const data = deskPayload();
    data.ctx = { ...data.ctx, setup: true } as Payload["ctx"];
    const t = await setup(data);
    const m = await settings(t.user);
    expect(m.queryByRole("button", { name: /^Agent/ })).toBeNull();
  });
  it("the desk's own page holds the orchestrator session", async () => {
    const t = await setup(deskPayload());
    const m = await deskPage(t.user);
    expect(m.getByRole("switch", { name: /^Notifications/ })).toBeTruthy();
    expect(m.getByRole("button", { name: /^Agent/ })).toBeTruthy();
    expect(m.getByRole("button", { name: /^Model/ })).toBeTruthy();
    expect(m.getByRole("button", { name: "Save orchestrator session" })).toBeTruthy();
  });
  it("read-only: no focus action, nothing to send", async () => {
    const t = await setup(deskPayload("w2"), { readOnly: true, link: "w2" });
    await main().findByText(/three steps/);
    expect(sent(t.calls, "focus")).toEqual([]);
    expect((main().getByRole("button", { name: "Approve plan" }) as HTMLButtonElement).disabled).toBe(true);
    expect(main().queryByRole("button", { name: "Reply" })).toBeNull();
  });

  it("keyboard: arrows move through the list", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w1.title!);
    await t.user.keyboard("{ArrowDown}");
    expect(await main().findByText(FULL.w2.title!)).toBeTruthy();
  });

  it("keyboard: j/k, gg/G and Cmd/Ctrl arrows move cards, focus follows and it is announced", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w1.title!);
    const status = () => document.querySelector("[data-said]")!.textContent;
    await t.user.keyboard("j");
    expect(await main().findByText(FULL.w2.title!)).toBeTruthy();
    expect(document.activeElement).toBe(row("w2"));
    expect(status()).toContain(FULL.w2.title!);
    await t.user.keyboard("k");
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
    expect(document.activeElement).toBe(row("w1"));
    await t.user.keyboard("jj");
    expect(await main().findByText(FULL.w3.title!)).toBeTruthy();
    await t.user.keyboard("gg");
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
    expect(document.activeElement).toBe(row("w1"));
    const keys = screen.getAllByRole("button").flatMap((b) => (b.dataset.key && b.dataset.key !== "home" ? [b.dataset.key] : []));
    const last = keys[keys.length - 1];
    await act(async () => void fireEvent.keyDown(document.activeElement!, { key: "G", shiftKey: true }));
    expect(await main().findByText(FULL[last].title!)).toBeTruthy();
    expect(document.activeElement).toBe(row(last));
    await act(async () => void fireEvent.keyDown(document.activeElement!, { key: "ArrowUp", metaKey: true }));
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
    expect(document.activeElement).toBe(row("w1"));
    await act(async () => void fireEvent.keyDown(document.activeElement!, { key: "ArrowDown", ctrlKey: true }));
    expect(await main().findByText(FULL[last].title!)).toBeTruthy();
  });

  it("keyboard: ? opens the shortcuts, and Esc closes it restoring focus", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w1.title!);
    const opener = screen.getByRole("button", { name: /^Desk status/ });
    opener.focus();
    await t.user.keyboard("?");
    const dlg = screen.getByRole("dialog", { name: "Keyboard shortcuts" });
    expect(document.activeElement).toBe(dlg);
    expect(within(dlg).getByText("Next card")).toBeTruthy();
    expect(within(dlg).getByText("First card")).toBeTruthy();
    await t.user.keyboard("j"); // stopped: the card stays w1
    expect(main().getByText(FULL.w1.title!)).toBeTruthy();
    await t.user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Keyboard shortcuts" })).toBeNull();
    expect(document.activeElement).toBe(opener);
    await t.user.keyboard("?");
    expect(screen.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeTruthy();
    await t.user.keyboard("?");
    expect(screen.queryByRole("dialog", { name: "Keyboard shortcuts" })).toBeNull();
  });

  it("keyboard: ? in a field is text, not the shortcuts", async () => {
    const t = await openCard("w2");
    const box = await replyBox();
    await t.user.type(box, "?");
    expect(box.value).toBe("?");
    expect(screen.queryByRole("dialog", { name: "Keyboard shortcuts" })).toBeNull();
  });

  it("keyboard: Esc leaves Instructions for the card list", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w1.title!);
    await t.user.click((await deskPage(t.user)).getByRole("button", { name: "Instructions" }));
    await act(() => t.store.poll());
    await screen.findByRole("main", { name: "Instructions" });
    await t.user.keyboard("{Escape}");
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
  });

  it("keyboard: Esc leaves a phone card for the list, with focus on its row", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === PHONE, addEventListener: () => {}, removeEventListener: () => {} }));
    Element.prototype.scrollIntoView = () => {};
    try {
      const phone = await setup(deskPayload());
      await phone.user.click(row("w2"));
      expect(await main().findByText(FULL.w2.title!)).toBeTruthy();
      await phone.user.keyboard("{Escape}");
      expect(screen.queryByRole("main", { name: "Card" })).toBeNull();
      expect(document.activeElement).toBe(row("w2"));
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("keyboard: a popover takes focus and keeps Tab inside it", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w1.title!);
    const opener = screen.getByRole("button", { name: "Ask the Build orchestrator" });
    await t.user.click(opener);
    const dlg = screen.getByRole("dialog", { name: "Ask the Build orchestrator" });
    expect(dlg.contains(document.activeElement)).toBe(true);
    const all = [...dlg.querySelectorAll<HTMLElement>("button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled)")];
    const [first, last] = [all[0], all[all.length - 1]];
    last.focus();
    fireEvent.keyDown(last, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    first.focus();
    fireEvent.keyDown(first, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    await t.user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Ask the Build orchestrator" })).toBeNull();
    expect(document.activeElement).toBe(opener);
  });
});

describe("the card list's layout", () => {
  const sep = () => screen.getByRole("separator", { name: "Resize the card list" });
  const nav = () => screen.getByRole("navigation", { name: "Cards", hidden: true });

  it("the edge resizes from the keyboard, saved once the steps stop, and never moves the selection", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w1.title!);
    sep().focus();
    expect(sep().getAttribute("aria-valuemin")).toBe("224");
    expect(sep().getAttribute("aria-valuemax")).toBe(String(Math.round(window.innerWidth / 2)));
    await t.user.keyboard("{ArrowRight}");
    expect(sep().getAttribute("aria-valuenow")).toBe("240");
    await t.user.keyboard("{Shift>}{ArrowRight}{/Shift}");
    expect(sep().getAttribute("aria-valuenow")).toBe("304");
    await t.user.keyboard("{ArrowLeft}");
    expect(sep().getAttribute("aria-valuenow")).toBe("288");
    expect(nav().style.getPropertyValue("--list-w")).toBe("288px");
    expect(main().getByText(FULL.w1.title!)).toBeTruthy(); // the arrows stayed on the edge
    expect(sent(t.calls, "layout.set")).toEqual([]);
    await act(() => new Promise((r) => setTimeout(r, 350)));
    expect(sent(t.calls, "layout.set")).toEqual([{ listWidth: 288 }]);
    await t.user.keyboard("{End}");
    expect(sep().getAttribute("aria-valuenow")).toBe(String(Math.round(window.innerWidth / 2)));
    await t.user.keyboard("{Home}");
    expect(sep().getAttribute("aria-valuenow")).toBe("224");
    await t.user.dblClick(sep());
    expect(nav().style.getPropertyValue("--list-w")).toBe("");
  });

  it("opens with the width the worker kept", async () => {
    const p = deskPayload();
    p.ctx = { ...p.ctx, layout: { listWidth: 300 } };
    await setup(p);
    expect(nav().style.getPropertyValue("--list-w")).toBe("300px");
    expect(nav().className).toContain("w-[min(var(--list-w),50vw)]");
  });

  it("read-only: the edge still resizes, nothing is saved", async () => {
    const t = await setup(deskPayload(), { readOnly: true });
    sep().focus();
    await t.user.keyboard("{Home}");
    expect(sep().getAttribute("aria-valuenow")).toBe("224");
    await act(() => new Promise((r) => setTimeout(r, 350)));
    expect(sent(t.calls, "layout.set")).toEqual([]);
  });
});

describe("the card", () => {
  it("questions: the context, the body, one question at a time with the recommended option first, and a reply", async () => {
    await openCard("w1");
    const m = main();
    expect(m.queryByRole("region", { name: "Context" })).toBeNull(); // folded, and no side without pictures
    expect(m.queryByRole("complementary", { name: "About the item" })).toBeNull();
    const ask = m.getByRole("region", { name: "Your answer" });
    expect(m.getByRole("heading", { level: 3 }).textContent).toBe(FULL.w1.title);
    const facts = document.querySelector("[data-facts]")!;
    expect([...facts.children].map((x) => x.textContent)).toEqual(["Issue #74", "Build", expect.stringMatching(/^waiting \d+/), "Context"]);
    const q1 = m.getByText((_, el) => el?.getAttribute("data-question") === "q1");
    expect([...q1.querySelectorAll("[data-option]")].map((x) => x.getAttribute("data-option"))).toEqual(["Push now", "Not yet", "Other"]);
    expect(within(q1).getByText("Recommended")).toBeTruthy();
    expect(ask.querySelectorAll("[data-question]")).toHaveLength(1);
    expect(within(ask).getByText("1 of 3")).toBeTruthy();
    expect(actionButtons().map((b) => b.textContent)).toEqual(["Next"]);
    expect((await replyBox()).placeholder).toBe("Add a note (optional)");
  });

  it("a pick goes on to the next question, the last step shows them all, and only Send sends them as `answer`", async () => {
    const t = await openCard("w1");
    const q = () => document.querySelector("[data-question]")?.getAttribute("data-question");
    await t.user.click(option("q1", "Push now").closest("label")!);
    await waitFor(() => expect(q()).toBe("q2"));
    // Other opens its field, which has the focus; only words in it are an answer, and they stay while another option is picked
    const next = () => main().queryByRole("button", { name: "Next" }) as HTMLButtonElement | null;
    const own = () => main().queryByRole("textbox", { name: "Who: your own answer" });
    await t.user.click(option("q2", "Other"));
    expect([document.activeElement === own(), q()]).toEqual([true, "q2"]);
    await t.user.keyboard("Me");
    await t.user.click(next()!);
    expect(q()).toBe("q3");
    // any of these: it waits for Next
    await t.user.click(option("q3", "e2e"));
    await t.user.click(option("q3", "lint"));
    await t.user.click(next()!);
    expect(q()).toBeUndefined();
    const rows = () => [...document.querySelectorAll("[data-change]")].map((x) => x.textContent);
    expect(rows()).toEqual(["PushPush nowChange", "WhoMeChange", "Checkse2e, lintChange"]);
    // a row goes back to its question, and its new pick comes back here
    await t.user.click(document.querySelector('[data-change="q1"]')!);
    await t.user.click(option("q1", "Not yet").closest("label")!);
    await waitFor(() => expect(rows()[0]).toBe("PushNot yetChange"));
    expect(sent(t.calls, "answer")).toEqual([]);
    await t.user.type(await replyBox(), "Thanks");
    await t.user.click(main().getByRole("button", { name: "Send 3 answers" }));
    expect(sent(t.calls, "answer")).toEqual([
      { key: "w1", card: 2, answers: { q1: { picks: ["Not yet"] }, q2: { picks: [], other: "Me" }, q3: { picks: ["lint", "e2e"] } }, text: "Thanks" },
    ]);
  });

  it("with keys alone, from the first question to Send: the focus goes along, and a note sends nothing before the last step", async () => {
    const t = await openCard("w1");
    const q = () => document.querySelector("[data-question]")?.getAttribute("data-question");
    const held = () => document.activeElement?.closest("[data-question], [data-change]");
    option("q1", "Push now").focus();
    await t.user.keyboard(" ");
    await t.user.type(await replyBox(), "Thanks{Control>}{Enter}{/Control}"); // goes on, and sends nothing
    expect([sent(t.calls, "answer"), q()]).toEqual([[], "q2"]);
    await t.user.click(main().getByRole("heading", { level: 3 }));
    option("q2", "The session").focus();
    await t.user.keyboard(" ");
    main().getByRole("button", { name: "Next" }).focus();
    await t.user.keyboard("{Enter}");
    expect([q(), held()?.getAttribute("data-question")]).toEqual(["q3", "q3"]);
    // one may be passed over: it shows as open at the end
    main().getByRole("button", { name: "Next" }).focus();
    await t.user.keyboard("{Enter}");
    expect([q(), held()?.getAttribute("data-change")]).toEqual([undefined, "q1"]);
    expect([...document.querySelectorAll("[data-change]")].map((x) => x.textContent)).toEqual(["PushPush nowChange", "WhoThe sessionChange", "ChecksNo answer yetChange"]);
    await t.user.keyboard("{Enter}"); // Change, and back
    expect([q(), (document.activeElement as HTMLInputElement).checked]).toEqual(["q1", true]);
  });

  it("a reply alone sends, with the questions answered so far", async () => {
    const t = await openCard("w1");
    await t.user.click(option("q1", "Not yet"));
    await waitFor(() => expect(document.querySelector('[data-question="q2"]')).toBeTruthy());
    await t.user.type(await replyBox(), "Wait for the demo");
    for (const _ of ["q2", "q3"]) await t.user.click(await main().findByRole("button", { name: "Next" }));
    await t.user.click(main().getByRole("button", { name: "Send" }));
    expect(sent(t.calls, "answer")).toEqual([{ key: "w1", card: 2, answers: { q1: { picks: ["Not yet"] } }, text: "Wait for the demo" }]);
  });

  it("Ctrl+Enter in the reply box presses the filled button", async () => {
    const t = await openCard("w3");
    await t.user.type(main().getByRole("textbox", { name: /Reply on/ }), "Looks right{Control>}{Enter}{/Control}");
    expect(sent(t.calls, "answer")).toEqual([{ key: "w3", card: 3, text: "Looks right" }]);
  });

  it("buttons: each one, the recommended one first and filled, with its reason once; a click sends it", async () => {
    const t = await openCard("w2");
    const bs = actionButtons();
    expect(bs.map((b) => b.textContent)).toEqual(["Approve plan", "Send back", "Drop"]);
    expect([document.querySelector("[data-why]")?.textContent, main().queryByText("Recommended")]).toEqual([`Why it recommends this: ${FULL.w2.card!.why}`, null]);
    expect(bs.map((b) => b.getAttribute("data-primary"))).toEqual(["true", null, null]);
    await t.user.click(bs[0]);
    expect(sent(t.calls, "answer")).toEqual([{ key: "w2", card: 1, button: "Approve plan" }]);
  });

  it("a button carries the reply typed above it", async () => {
    const t = await openCard("w2");
    await t.user.type(await replyBox(), "Split step 2 in two.");
    await t.user.click(main().getByRole("button", { name: "Send back" }));
    expect(sent(t.calls, "answer")).toEqual([{ key: "w2", card: 1, button: "Send back", text: "Split step 2 in two." }]);
  });

  it("buttons: a typed reply sends on its own, and nothing typed offers no such button", async () => {
    const t = await openCard("w2");
    expect(main().queryByRole("button", { name: "Send reply only" })).toBeNull();
    await t.user.type(await replyBox(), "Do step 3 first.");
    await t.user.click(main().getByRole("button", { name: "Send reply only" }));
    expect(sent(t.calls, "answer")).toEqual([{ key: "w2", card: 1, text: "Do step 3 first." }]);
  });

  it("the line under the title links the PR, and the context the issue it began as; with no PR the line has the issue", async () => {
    const p = deskPayload(null, 1, "idle", ["w33", "w2"]);
    const links = (sel: string) => [...document.querySelectorAll(`${sel} a`)].map((a) => [a.textContent, a.getAttribute("href")]);
    const [issue, pr] = [["Issue #120", "https://github.com/acme/widgets/issues/120"], ["PR #143", "https://github.com/acme/widgets/pull/143"]];
    const about = FULL.w33.context;
    try {
      for (const context of [about, undefined]) {
        FULL.w33.context = context;
        await openCard("w33", structuredClone(p));
        await openContext();
        expect([links("[data-facts]"), links("[data-context]")]).toEqual([[pr], [issue]]);
        await userEvent.click(row("w2"));
        expect(links("[data-facts]")).toEqual([["Issue #52", FULL.w2.url]]);
        cleanup();
      }
    } finally {
      FULL.w33.context = about;
    }
  });

  it("a body alone: the reply box is the answer, and Send needs words", async () => {
    const t = await openCard("w3");
    const reply = main().getByRole("textbox", { name: /Reply on/ }) as HTMLTextAreaElement;
    expect(reply.placeholder).toBe("Write your reply");
    const send = main().getByRole("button", { name: "Send" }) as HTMLButtonElement;
    expect(send.disabled).toBe(true);
    await t.user.type(reply, "   ");
    expect(send.disabled).toBe(true);
    await t.user.type(reply, "The scroll jumps once.");
    await t.user.click(send);
    expect(sent(t.calls, "answer")).toEqual([{ key: "w3", card: 3, text: "The scroll jumps once." }]);
  });

  it("media: data: images, a video's poster with its caption, link and why; no video element", async () => {
    await openCard("w3");
    const m = within(await main().findByRole("region", { name: "Images and videos" }));
    expect((m.getByRole("img", { name: "The sidebar after the third refresh" }) as HTMLImageElement).src).toMatch(/^data:image\/png/);
    expect(m.getByRole("img", { name: "A frame of Three refreshes" })).toBeTruthy();
    // the words are the shown one's
    expect(m.queryByText("the page cannot play video; open the recording")).toBeNull();
    expect(m.getByText("trace.json")).toBeTruthy();
    expect(document.querySelector("video")).toBeNull();
  });

  it("answered: what was sent in place of the ask, and Undo sends undo", async () => {
    const t = await openCard("w4");
    const s = within(main().getByRole("region", { name: "Your answer" }));
    expect(s.getByText((_, el) => el?.tagName === "P" && el.textContent === "You answered: Merge.")).toBeTruthy();
    expect(s.getByText("Your words: Squash it, please.")).toBeTruthy();
    expect(main().queryByRole("textbox", { name: /Reply on/ })).toBeNull();
    expect(document.querySelector("[data-state]")!.textContent).toBe("Sent");
    await t.user.click(s.getByRole("button", { name: "Undo" }));
    expect(sent(t.calls, "undo")).toEqual([{ key: "w4" }]);
  });

  it("answered on a drafted review: what became of each part", async () => {
    const it = structuredClone(FULL.w34);
    Object.assign(it, { state: "answered", group: "wait" });
    it.answer = { n: 2, button: "Comment", replies: [{ i: 0 }, { i: 3, skip: true }], review: "review text edited; comments 1, 2 as drafted; comment 3 skipped" };
    const was = FULL.w34;
    FULL.w34 = it;
    try {
      await openCard("w34", deskPayload(null, 1, "idle", ["w34", "w2"]));
      const s = main().getByRole("region", { name: "Your answer" });
      expect(s.querySelector("[data-sent-review]")?.textContent).toBe(`Drafted review: ${it.answer.review}.`);
      expect(s.querySelector("[data-sent-replies]")).toBeNull();
    } finally {
      FULL.w34 = was;
    }
  });

  it("answered with a form: each question's answer", async () => {
    await openCard("w5");
    const s = main().getByRole("region", { name: "Your answer" });
    expect([...s.querySelectorAll("[data-sent-answer]")].map((x) => x.textContent)).toEqual(["FormatJSON", "WhereOther: Next to the manifest"]);
  });

  it("Undo brings the card back with the reply as it was", async () => {
    const p = deskPayload();
    const t = await openCard("w2", p);
    await t.user.type(await replyBox(), "Go");
    await t.user.click(main().getByRole("button", { name: "Approve plan" }));
    const at = "2026-12-10T14:00:00Z";
    const answered = () => {
      p.items = p.items!.map((x) => (x.key === "w2" ? { ...x, state: "answered" as const, group: "wait" as const, updatedAt: at } : x));
      p.focus = { ...structuredClone(FULL.w2), state: "answered", group: "wait", updatedAt: at, answer: { n: 1, button: "Approve plan", text: "Go" } };
      p.ctx = { ...p.ctx, rev: (p.ctx?.rev || 0) + 1 };
    };
    answered();
    await act(() => t.store.poll());
    // the queue moves on; back to the answered one, now in progress
    expect(await main().findByText(FULL.w3.title!)).toBeTruthy();
    await t.user.click(row("w2"));
    answered();
    await act(() => t.store.poll());
    expect(await main().findByText("Your words: Go")).toBeTruthy();
    await t.user.click(main().getByRole("button", { name: "Undo" }));
    p.items = p.items!.map((x) => (x.key === "w2" ? { ...x, state: "open" as const, group: "need" as const, updatedAt: "2026-12-10T14:01:00Z" } : x));
    p.focus = { ...structuredClone(FULL.w2), updatedAt: "2026-12-10T14:01:00Z" };
    p.ctx = { ...p.ctx, rev: 99 };
    await act(() => t.store.poll());
    expect(((await main().findByRole("textbox", { name: /Reply on/ })) as HTMLTextAreaElement).value).toBe("Go");
  });

  it("a card cut to fit says to open the session and offers no ask", async () => {
    await openCard("w7");
    expect(main().getByText(/cut to fit the page; open the session to read it/)).toBeTruthy();
    expect(main().queryByRole("region", { name: "Your answer" })).toBeNull();
    expect(main().queryByRole("textbox", { name: /Reply on/ })).toBeNull();
  });

  it("a worker refusal shows under the ask", async () => {
    const p = deskPayload();
    const t = await openCard("w2", p);
    p.ctx = { ...p.ctx, rev: 7, msgs: { w2: "The card changed since you read it; read it again." }, msgAt: { w2: 2 } };
    await act(() => t.store.poll());
    expect(main().getByText("The card changed since you read it; read it again.")).toBeTruthy();
  });

  it("Updates: read-only, oldest first, without what a closed card's record shows; old messages stay", async () => {
    await openCard("w1");
    const c = main().getByRole("region", { name: "Updates" });
    const lines = [...c.querySelectorAll("[data-feed]")];
    // "Started the session" is card 1's report, in History
    expect(lines.map((l) => l.getAttribute("data-feed"))).toEqual(["you", "orch"]);
    expect(lines[0].textContent).toMatch(/^You.*Check the sidebar too/);
    expect(lines[1].querySelector("strong")!.textContent).toBe("same commit");
    expect(lines[1].querySelector("time")!.getAttribute("dateTime")).toBe("2026-12-10T12:45:00Z");
    expect(main().getAllByText("Started the session on build/w1-theme.")).toHaveLength(1);
    // nowhere to write but the reply
    expect(within(c).queryByRole("textbox")).toBeNull();
    expect(main().queryByText(/Message the orchestrator/)).toBeNull();
    expect(main().queryByRole("region", { name: "Conversation" })).toBeNull();
  });

  it("an item in progress: no ask, and its updates whole in its place", async () => {
    await openCard("w8");
    expect(main().queryByRole("region", { name: "Your answer" })).toBeNull();
    expect(document.querySelector("[data-state]")!.textContent).toBe("In progress");
    const c = main().getByRole("region", { name: "Updates" });
    expect(c.closest("aside")).toBeNull();
    expect(c.querySelectorAll(":scope > ol > [data-feed]")).toHaveLength(4);
    expect(main().queryByRole("textbox")).toBeNull();
  });

  it.each([
    ["w4", "Your answer", () => FULL.w4.answer!, "You answered in the terminal: Merge."],
    ["w11", "History", () => FULL.w11.history![1].answer!, "Draft: No in the terminal"],
  ])("an answer given in the terminal says so (%s)", async (key, name, given, want) => {
    given().from = "terminal";
    try {
      await openCard(key);
      expect(main().getByRole("region", { name }).textContent).toContain(want);
    } finally {
      delete given().from;
    }
  });

  it("no updates, no section; a refusal still shows on an item with no card", async () => {
    const p = deskPayload();
    const t = await openCard("w2", p);
    expect(main().queryByRole("region", { name: "Updates" })).toBeNull();
    await t.user.click(row("w8"));
    await act(() => t.store.poll());
    p.ctx = { ...p.ctx, rev: 9, msgs: { w8: "That card is gone." }, msgAt: { w8: 2 } };
    await act(() => t.store.poll());
    expect(main().getByText("That card is gone.")).toBeTruthy();
  });

  it("history: a done item's closed cards, newest first, each with what it asked, the answer and what came of it", async () => {
    await openCard("w11");
    expect(main().getByText("Merged as 4d5e6f7.", { selector: "[data-result]" })).toBeTruthy();
    const h = main().getByRole("region", { name: "History" });
    const recs = [...h.querySelectorAll("[data-record]")];
    expect(recs.map((r) => r.getAttribute("data-record"))).toEqual(["3", "2", "1"]);
    expect(h.querySelector("summary")!.textContent).toMatch(/^History · 2 decisions · .+ ago: Draft: No$/);
    expect(h.querySelector("details")!.open).toBe(true); // no card waits
    const parts = (r: Element) => [...r.querySelectorAll("dl > div")].map((x) => [x.querySelector("dt")!.firstChild!.textContent, x.querySelector("dd")!.textContent]);
    expect(parts(recs[0])).toEqual([["Asked", "Card 3Merge #40?"], ["Closed", "EndedThe item ended while it was open."], ["Result", "Merged as 4d5e6f7."]]);
    expect(parts(recs[1])).toEqual([["Asked", "Card 2Open the PR?DraftOpen as a draft?"], ["You", "Draft: No Ready for review."], ["Result", "Opened #40."]]);
    expect(recs[2].textContent).toContain("reword the help text");
  });
});

describe("Split view", () => {
  const openedBy = (calls: Call[]) => calls.filter((c) => c.method === "openSession").map((c) => c.params);
  /** the one beside the status; a phone's is also under an open card */
  const askButton = () => screen.queryAllByRole("button", { name: "Ask the Build orchestrator" }).find((b) => !b.closest("[data-card-bar]"))!;
  const askBox = () => document.querySelector<HTMLElement>("[data-ask-desk]");
  const desk = async () => {
    const p = deskPayload();
    const t = await setup(p);
    const first = p.orch!.session!;
    /** the worker's next push, with another orchestrator session */
    const orch = async (session: string | null) => {
      p.orch = { ...p.orch, session };
      p.ctx = { ...p.ctx, rev: (p.ctx?.rev || 0) + 1 };
      await act(() => t.store.poll());
    };
    const pane = (sessionId: string | null, splitView?: boolean) =>
      act(() => t.push("selection", splitView === undefined ? { sessionId } : { sessionId, splitView }));
    return { ...t, first, orch, pane };
  };

  it("one press beside Ask opens the orchestrator; the button is gone while the pane shows it; no card changes the pane", async () => {
    const t = await desk();
    await t.pane(null);
    const openButton = () => screen.queryByRole("button", { name: "Open the Build orchestrator" });
    await t.user.click(openButton()!);
    expect(openedBy(t.calls)).toEqual([{ id: t.first }]);
    await t.pane(t.first);
    expect(openButton()).toBeNull();
    for (const key of ["w2", "w3", "w8", "home"]) await t.user.click(row(key));
    expect(openedBy(t.calls)).toHaveLength(1);
    await t.pane(null);
    expect(openButton()).toBeTruthy();
  });

  it("a page that only reads has no Ask, and the desk's page still opens its session", async () => {
    const t = await desk();
    act(() => t.push("context", { readOnly: true }));
    expect(askButton()).toBeUndefined();
    await t.user.click((await deskPage(t.user)).getByRole("button", { name: "Open the Build orchestrator" }));
    expect(openedBy(t.calls)).toEqual([{ id: t.first }]);
  });

  it.each([undefined, false, true])("splitView %s: an empty pane stays empty", async (splitView) => {
    const t = await desk();
    await t.pane(null, splitView);
    await t.orch("orch-9");
    expect(openedBy(t.calls)).toEqual([]);
  });

  it("a pane the maintainer closed stays closed, also when a new orchestrator comes", async () => {
    const t = await desk();
    await t.pane(t.first, true);
    await t.pane(null, true);
    await t.orch("orch-9");
    expect(openedBy(t.calls)).toEqual([]);
  });

  it("a new orchestrator takes the pane over from the last, across the time there is none", async () => {
    const t = await desk();
    await t.pane(t.first);
    await t.orch(null);
    expect(openedBy(t.calls)).toEqual([]);
    await t.orch("orch-9");
    expect(openedBy(t.calls)).toEqual([{ id: "orch-9" }]);
    await t.pane("orch-9");
    await act(() => t.store.poll());
    expect(openedBy(t.calls)).toHaveLength(1);
  });

  it("another session in the pane is left alone", async () => {
    const t = await desk();
    await t.pane("sess-w1", true);
    await t.orch("orch-9");
    expect(openedBy(t.calls)).toEqual([]);
  });

  it.each([true, undefined, false])("a card's session opens in split view when the host has it (%s), else in a browser tab", async (splitView) => {
    const t = await openCard("w1");
    act(() => t.push("selection", splitView === undefined ? { sessionId: null } : { sessionId: null, splitView }));
    const open = vi.spyOn(window, "open").mockReturnValue(null);
    await openContext();
    await t.user.click(main().getByRole("button", { name: "Open the session" }));
    if (splitView === true) {
      expect(openedBy(t.calls)).toEqual([{ id: "sess-w1" }]);
      expect(open).not.toHaveBeenCalled();
      act(() => t.push("selection", { sessionId: "sess-w1", splitView: true }));
      expect(main().queryByRole("button", { name: "Open the session" })).toBeNull();
    } else {
      expect(open.mock.calls).toEqual([["/session/sess-w1", "_blank", "noopener"]]);
      expect(openedBy(t.calls)).toEqual([]);
    }
    open.mockRestore();
  });

  it("a phone opens a card's session in place, from its context", async () => {
    onPhone();
    const t = await openCard("w1");
    await t.user.click(main().getByRole("button", { name: "Context" }));
    await t.user.click(main().getByRole("button", { name: "Open the session" }));
    expect(openedBy(t.calls).at(-1)).toEqual({ id: "sess-w1" });
  });

  it.each([["desktop", false], ["phone", true]])("%s: a card says that its work session is gone, and nothing when it had none", async (_, phone) => {
    if (phone) onPhone();
    const p = deskPayload();
    const gone = p.items!.find((x) => x.key === "w2")!;
    const was = FULL.w2;
    const ended = { session: null, sessionGone: { at: "2026-12-10T13:50:00Z", how: "removed" } };
    Object.assign(gone, ended);
    FULL.w2 = { ...was, ...ended } as unknown as typeof was;
    await openCard("w2", p);
    await userEvent.click(main().getByRole("button", { name: "Context" }));
    expect(main().getByText("Work session gone")).toBeTruthy();
    expect(main().queryByRole("button", { name: "Open the session" })).toBeNull();
    cleanup();
    FULL.w2 = was;
    await openCard("w6");
    expect(main().queryByText(/^Work session/)).toBeNull();
  });

  const rows: Payload["sessions"] = [
    { id: "s0", key: "w2", role: "review", state: "archived", archived: true },
    { id: "s1", key: "w2", role: "work", state: "idle", status: "Waiting" },
    { id: "s2", key: "w2", role: "review", state: "stopped", status: "Error" },
  ];
  const said = ["Work session: waiting", "Review session: in error", "Review session: archived"];
  it.each([
    ["the full item", true, {}, said],
    ["only its summary", true, null, said],
    ["an item with no names of its panes", true, { panes: undefined }, said],
    ["an item cut to its summary", true, "cut", said],
    ["the full item", false, {}, []], // its panes tell
    ["a failed read of its panes", false, "failed", said],
    ["a page that lost the worker", false, "lost", said],
    ["an answer with no pane in it", false, "empty", said],
    ["an item with no names of its panes", false, { panes: undefined }, said],
    ["an item cut to its summary", false, "cut", said],
  ] as const)("the card says what its sessions do and has one button for it: %s, read-only %s", async (_, readOnly, shape, want) => {
    const was = FULL.w2;
    for (const end of [{ session: "s1" }, { session: null, sessionGone: { at: "2026-12-10T13:50:00Z", how: "removed" } }]) {
      const p = deskPayload("w2");
      p.sessions = rows;
      const sum = Object.assign(p.items!.find((x) => x.key === "w2")!, end);
      const full = { ...was, panes: ["agent"], ...end } as Item;
      p.focus = shape === null ? null : shape === "cut" ? ({ key: "w2", title: sum.title, state: "open", cut: true } as Item) : { ...full, ...(typeof shape === "string" ? {} : shape) };
      const lost = Promise.reject(new Error("offline"));
      lost.catch(() => {});
      PANES.w2 = shape === "lost" ? (lost as never) : shape === "failed" ? { ok: false, error: "Not now." } : shape === "empty" ? { ok: true, panes: {} } : { ok: true, panes: { agent: { sessions: [{ id: "s1", role: "work", status: "Waiting" }] } } };
      if (!readOnly) FULL.w2 = p.focus!;
      await openCard("w2", p, { readOnly });
      const fold = main().queryByRole("button", { name: "Context" });
      if (fold) await userEvent.click(fold);
      await waitFor(() => expect([...document.querySelectorAll("[data-session-state]")].map((x) => x.textContent)).toEqual(want));
      if (shape === "failed") expect(main().getByText("Not now.")).toBeTruthy();
      expect([main().queryAllByRole("button", { name: "Open the session" }).length, main().queryAllByText("Work session gone").length]).toEqual(end.session ? [1, 0] : [0, 1]);
      if (shape === "cut") expect([actionButtons().length, main().getAllByText(/^The card was cut to fit the page/).length]).toEqual([0, 1]);
      cleanup();
      FULL.w2 = was;
      delete PANES.w2;
    }
  });

  it("the button beside the status asks in a box, on the home too", async () => {
    const t = await setup(deskPayload());
    await t.user.click(row("home"));
    await t.user.click(askButton());
    const box = within(screen.getByRole("dialog", { name: "Ask the Build orchestrator" }));
    await t.user.type(box.getByRole("textbox"), "What is queued?{Control>}{Enter}{/Control}");
    expect(sent(t.calls, "ask")).toEqual([{ text: "What is queued?" }]);
    expect(sent(t.calls, "answer")).toEqual([]);
    expect(askBox()).toBeNull();
    expect(document.activeElement).toBe(askButton());
  });

  it("a question of the desk stops waiting once a card answered it", async () => {
    const p = deskPayload();
    const at = "2026-12-10T13:00:00Z";
    FULL.w2.feed = [{ at, by: "you", text: "What is queued?", ask: true }];
    try {
      const t = await setup(p);
      await t.user.click(row("w2"));
      await act(() => t.store.poll());
      expect(document.querySelector("[data-waits]")).toBeTruthy();
      FULL.w2.feed = [{ at, by: "you", text: "What is queued?", ask: true, answered: 1 }];
      await t.user.click(row("w3"));
      await t.user.click(row("w2"));
      await act(() => t.store.poll());
      expect(document.querySelector("[data-ask]")).toBeTruthy();
      expect(document.querySelector("[data-waits]")).toBeNull();
    } finally {
      delete FULL.w2.feed;
    }
  });

  it("drafted comments: read first with what they answer, grouped by file, edited after Edit, skipped a file at a time", async () => {
    const t = await openCard("w34", payloadFor("review"));
    const list = main().getByRole("region", { name: "Drafted review" });
    expect([...list.querySelectorAll("[data-reply-group]")].map((g) => g.getAttribute("data-reply-group"))).toEqual([
      "src/plugins/index.rs",
      "docs/plugins.md",
    ]);
    expect(within(list).queryByRole("textbox")).toBeNull();
    await t.user.click(within(list).getByRole("button", { name: "Edit Comment 3: docs/plugins.md" }));
    const box = within(list).getByRole("textbox", { name: "Comment 3: docs/plugins.md" });
    await t.user.clear(box);
    await t.user.type(box, "Say the cache lives 15 minutes.");
    await t.user.click(within(within(list).getByRole("region", { name: "src/plugins/index.rs" })).getByRole("checkbox", { name: "Skip all" }));
    expect(list.querySelector("[data-reply-item='1']")!.getAttribute("data-skipped")).toBe("true");
    expect(list.querySelector("[data-reply-item='2']")!.getAttribute("data-skipped")).toBe("true");
    await t.user.click(main().getByRole("button", { name: "Comment" }));
    expect(sent(t.calls, "answer")).toMatchObject([{ key: "w34", button: "Comment", replies: [{ i: 1, skip: true }, { i: 2, skip: true }, { i: 3, body: "Say the cache lives 15 minutes." }] }]);
  });

  it("un-ticking Skip all brings back each part as it was: its edit, and a skip of its own", async () => {
    const t = await openCard("w34", payloadFor("review"));
    const list = main().getByRole("region", { name: "Drafted review" });
    const group = within(within(list).getByRole("region", { name: "src/plugins/index.rs" }));
    await t.user.click(group.getByRole("button", { name: /^Edit Comment 2/ }));
    await t.user.type(group.getByRole("textbox"), " Keep it.");
    await t.user.click(list.querySelector<HTMLInputElement>("[data-reply-skip='1']")!);
    const all = group.getByRole("checkbox", { name: "Skip all" });
    await t.user.click(all);
    expect(list.querySelector("[data-reply-item='2']")!.getAttribute("data-skipped")).toBe("true");
    await t.user.click(all);
    expect(list.querySelector("[data-reply-item='1']")!.getAttribute("data-skipped")).toBe("true");
    expect(list.querySelector("[data-reply-item='2']")!.getAttribute("data-skipped")).toBeNull();
    expect(list.querySelector("[data-reply-text='2']")!.textContent).toBe("Nit: `unwrap_or_default` reads better here. Keep it.");
  });

  it("an empty draft opens the folded block, which stays open once it is written or skipped", async () => {
    const t = await openCard("w20", payloadFor("replies"));
    const block = main().getByRole("region", { name: "Drafted replies" }).querySelector("details")!;
    const change = (value: { body?: string; skip?: boolean } | null) => act(() => t.store.dispatch({ type: "reply", key: draftKey(FULL.w20), i: 2, value }));
    change({ body: "Edited while folded." });
    expect(block.open).toBe(false);
    change({ body: "" });
    expect(block.open).toBe(true);
    await t.user.click(block.querySelector("summary")!);
    expect(block.open).toBe(true);
    await t.user.click(block.querySelector<HTMLInputElement>("[data-reply-skip='2']")!);
    expect(block.open).toBe(true);
    expect(within(block).getByRole("heading").textContent).toBe("3 drafted replies · PR #6858 · 1 skipped");
  });

  it("the line over the drafts names the PRs they go to, or counts them", () => {
    const to = (...prs: number[]) => prs.map((pr, i) => ({ i: i + 1, pr, body: "Done." }));
    expect(repliesLine(to(7))).toBe("1 drafted reply · PR #7");
    expect(repliesLine(to(7, 9, 7))).toBe("3 drafted replies · PR #7, PR #9");
    expect(repliesLine(to(1, 2, 3, 4))).toBe("4 drafted replies · 4 PRs");
  });

  it("a drafted reply shows the comment it answers", async () => {
    await openCard("w20", payloadFor("replies"));
    const q = main().getByRole("region", { name: "Drafted replies" }).querySelector("[data-reply-quote='1']")!;
    expect(q.textContent).toContain("carol");
    expect(q.textContent).toContain("two profiles read one cache");
  });

  it("the phone bar's Ask sends a question about the card from a sheet, and answers nothing", async () => {
    onPhone();
    const t = await openCard("w1");
    const bar = document.querySelector<HTMLElement>("[data-card-bar]")!;
    await t.user.click(within(bar).getByRole("button", { name: "Ask the Build orchestrator" }));
    const sheet = within(screen.getByRole("dialog", { name: /^Ask the Build orchestrator about/ }));
    expect(document.activeElement).toBe(sheet.getByRole("textbox"));
    await t.user.type(sheet.getByRole("textbox"), "Did CI run on the fork?");
    await t.user.click(sheet.getByRole("button", { name: "Send" }));
    expect(sent(t.calls, "ask")).toMatchObject([{ key: "w1", text: "Did CI run on the fork?" }]);
    expect(sent(t.calls, "answer")).toEqual([]);
    expect(screen.queryByRole("dialog", { name: /^Ask the/ })).toBeNull();
  });

  it.each([
    ["the desk", "Ask the Build orchestrator", /^Your question to the Build orchestrator/],
    ["a card", "Ask about this card", /^Your question about /],
  ])("a held Ctrl+Enter asks %s once and presses nothing on the card, also when the answer was lost", async (_, open, label) => {
    for (const lost of [false, true]) {
      const t = await openCard("w1");
      const call = t.bridge.call;
      t.bridge.call = async <T,>(method: string, params?: object) => {
        const r = await call<T>(method, params);
        if (lost && (params as { method?: string } | undefined)?.method === "ask") throw new Error("action refused");
        return r;
      };
      await t.user.click(screen.getAllByRole("button", { name: open })[0]);
      await t.user.type(screen.getByRole("textbox", { name: label }), "What is queued?");
      for (let i = 0; i < 4; i++)
        await act(async () => void fireEvent.keyDown(document.activeElement!, { key: "Enter", ctrlKey: true, repeat: i > 0 }));
      expect(sent(t.calls, "ask")).toHaveLength(1);
      expect(sent(t.calls, "answer")).toEqual([]);
      cleanup();
    }
  });

  it("a question keeps its id until an answer came, so the worker can tell a repeat; the next one has its own", async () => {
    const t = await setup(deskPayload());
    const call = t.bridge.call;
    let lost = true;
    t.bridge.call = async <T,>(method: string, params?: object) => {
      const r = await call<T>(method, params);
      if (lost && (params as { method?: string } | undefined)?.method === "ask") throw new Error("action refused");
      return r;
    };
    await act(() => t.store.askDesk("build", "What is queued?"));
    lost = false;
    for (let i = 0; i < 2; i++) await act(() => t.store.askDesk("build", "What is queued?"));
    const [first, again, next] = actionsOf(t.calls, "ask").map((p) => p.id);
    expect(again).toBe(first);
    expect(next).not.toBe(first);
  });

  it("a question whose answer was lost keeps its id while others are sent", async () => {
    const t = await setup(deskPayload());
    const call = t.bridge.call;
    t.bridge.call = async <T,>(method: string, params?: { params?: { text?: string } }) => {
      const r = await call<T>(method, params);
      if (params?.params?.text === "Lost?") throw new Error("action refused");
      return r;
    };
    for (const text of ["Lost?", "Another?", "Lost?"]) await act(() => t.store.askDesk("build", text));
    const [first, other, again] = actionsOf(t.calls, "ask").map((p) => p.id);
    expect(again).toBe(first);
    expect(other).not.toBe(first);
  });

  it("a question on its way closes only the box it was sent from", async () => {
    const t = await openCard("w1");
    const call = t.bridge.call;
    let answer = () => {};
    t.bridge.call = async <T,>(method: string, params?: object) => {
      if ((params as { method?: string } | undefined)?.method === "ask") await new Promise<void>((ok) => (answer = ok));
      return call<T>(method, params);
    };
    const toggle = () => t.user.click(main().getByRole("button", { name: "Ask about this card" }));
    const box = () => main().queryByRole("textbox", { name: /^Your question about / });
    await toggle();
    await t.user.type(box()!, "Why this one?{Control>}{Enter}{/Control}");
    await toggle();
    await toggle(); // closed and opened again
    await act(async () => answer());
    expect(box()).toBeTruthy();
  });

  it("the card says how long it waits, as its row does, and has no buttons to other cards beside the list", async () => {
    const p = deskPayload();
    const t = await openCard("w2", p);
    const need = p.items!.filter((it) => it.group === "need").map((it) => it.key);
    const at = need.indexOf("w2");
    const { at: since } = t.store.get().waiting.find((c) => c.key === "w2")!;
    expect(main().getByText(`waiting ${age(since)}`)).toBeTruthy();
    expect(within(row("w2")).getByTitle("How long it waits").textContent).toBe(age(since));
    // the list beside it is the one way to another card
    expect([at >= 0, main().queryByRole("button", { name: "Next card" })]).toEqual([true, null]);
  });

  it("on a desktop, Ask under the card opens a box; Ctrl+Enter sends the question about the open card", async () => {
    const t = await openCard("w20", payloadFor("replies"));
    const card = main().getByRole("article");
    await t.user.click(within(card).getByRole("button", { name: "Ask about this card" }));
    const box = within(card).getByRole("textbox", { name: /^Your question about / });
    expect(document.activeElement).toBe(box);
    await t.user.type(box, "Which reply answers carol?{Control>}{Enter}{/Control}");
    expect(sent(t.calls, "ask")).toEqual([{ key: "w20", card: 4, text: "Which reply answers carol?" }]);
    expect(within(card).queryByRole("textbox", { name: /^Your question about / })).toBeNull();
    expect(sent(t.calls, "answer")).toEqual([]);
  });

  it("unsent text: the banner says it in full, with a way there while the pane does not show it", async () => {
    const p = deskPayload();
    const reason = "Your unsent text in the orchestrator is holding the desk's messages. Send it or clear it.";
    p.orch = { ...p.orch, status: "unsent", reason };
    const t = await setup(p);
    const banner = within(screen.getByRole("region", { name: "Warnings" }));
    expect(banner.getByText(reason)).toBeTruthy();
    await t.user.click(banner.getByRole("button", { name: "Orchestrator" }));
    expect(openedBy(t.calls)).toEqual([{ id: p.orch.session }]);
    act(() => t.push("selection", { sessionId: p.orch!.session }));
    expect(banner.queryByRole("button")).toBeNull();
  });

  it("a prompt in the orchestrator: the banner says so, with a way there while the pane does not show it", async () => {
    const p = deskPayload();
    p.orch = { ...p.orch, status: "waiting", reason: "It shows a prompt in its session: open it and answer (agent_waiting)" };
    const t = await setup(p);
    const banner = within(screen.getByRole("region", { name: "Warnings" }));
    expect(banner.getByText("The orchestrator shows a prompt and waits for your answer.")).toBeTruthy();
    await t.user.click(banner.getByRole("button", { name: "Orchestrator" }));
    expect(openedBy(t.calls)).toEqual([{ id: p.orch.session }]);
    act(() => t.push("selection", { sessionId: p.orch!.session }));
    expect(banner.queryByRole("button")).toBeNull();
    p.orch = { ...p.orch, stall: { kind: "quota", line: "usage limit reached" } }; // one line for one stop
    p.ctx = { ...p.ctx, rev: 9 };
    await act(() => t.store.poll());
    expect(banner.getAllByRole("listitem")).toHaveLength(1);
    expect(banner.getByText("Orchestrator stalled on a usage or billing limit")).toBeTruthy();
  });
});

describe("what the orchestrator reads as open", () => {
  it("Home tells the worker no card is open, once; a card again names it", async () => {
    const t = await openCard("w2");
    await t.user.click(row("home"));
    await act(() => t.store.poll());
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: null });
    const n = sent(t.calls, "focus").length;
    await act(() => t.store.poll());
    expect(sent(t.calls, "focus")).toHaveLength(n);
    await t.user.click(row("w2"));
    await act(() => t.store.poll());
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "w2" });
  });

  const pick = (t: { user: { click(e: Element): Promise<void> } }, name: string) => t.user.click(main().getByRole("radio", { name }));
  const on = (name: string) => (main().getByRole("radio", { name }) as HTMLInputElement).checked;

  it("Anything else goes with the focus and sends nothing else; another card is This card again", async () => {
    const t = await openCard("w2");
    expect(main().queryByRole("radiogroup")).toBeNull(); // only a session beside the page is typed to
    act(() => t.push("selection", { sessionId: "orch-2" }));
    expect(on("This card")).toBe(true);
    const before = t.calls.filter((c) => c.method === "action").length;
    await pick(t, "Anything else");
    expect(on("Anything else")).toBe(true);
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "w2", aside: true });
    expect(t.calls.filter((c) => c.method === "action")).toHaveLength(before + 1);
    await act(() => t.store.poll());
    expect(on("Anything else")).toBe(true);
    // at once, before the page has read a newer payload
    await pick(t, "This card");
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "w2" });
    await pick(t, "Anything else");
    await t.user.click(row("w1"));
    expect(on("This card")).toBe(true);
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "w1" });
    await t.user.click(row("w2"));
    expect(on("This card")).toBe(true);
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "w2" });
  });

  it("a page opened on a card left at Anything else puts it back to This card", async () => {
    const p = deskPayload("w2");
    p.ctx = { ...p.ctx, aside: true };
    const t = await setup(p, { link: "w2" });
    act(() => t.push("selection", { sessionId: "orch-2" }));
    await act(() => t.store.poll());
    expect(on("This card")).toBe(true);
    expect(sent(t.calls, "focus")).toEqual([{ key: "w2" }]);
  });
});

/** A dashboard with two desks on the one page: `on` says which are on, and desk.set changes it; `desk` is the one
 *  the page is opened on, and link "all" no desk: the overview. `gone`: the desks the worker has no room for. */
function twoDesks(o: { on?: string[]; desk?: string; link?: string; off?: object; calm?: boolean }) {
  const calls: Call[] = [];
  const bodies = { build: deskPayload(), review: reviewPayload() };
  if (o.calm) for (const b of Object.values(bodies)) b.items = b.items!.filter((x) => x.state !== "open");
  const acks: Record<string, string> = {};
  const worker = { viewed: [o.desk ?? "build"], gone: [] as string[] };
  const more: { progress?: Frame["progress"]; way?: Record<string, number>; refuse?: string; refuseAsk?: string; refusePause?: string; elsewhere?: string; state?: Record<string, DeskRow["state"]>; paused?: string } = {};
  let on = o.on ?? ["build", "review"];
  let push: Parameters<Bridge["subscribe"]>[0] = () => {};
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      calls.push({ method, params: p });
      if (method === "openSession" && more.refuse) throw new Error(more.refuse);
      if (method === "action" && p?.method === "ask" && more.refuseAsk) throw new Error(more.refuseAsk);
      if (method === "action" && p?.method === "desk.pause" && more.refusePause) throw new Error(more.refusePause);
      if (method === "plugins.uiState") {
        const body = uiBody(bodies, on, o.desk ?? "build", acks);
        const f = body.entries[1].payload as Frame;
        f.viewed = worker.viewed;
        f.progress = more.progress;
        for (const r of f.desks!.rows) {
          r.way = more.way?.[r.id];
          if (more.state?.[r.id]) r.state = more.state[r.id];
          if (more.paused === r.id || r.state === "paused") r.paused = true;
        }
        for (const b of Object.values(f.bodies!)) if ("off" in b) Object.assign(b, o.off);
        for (const id of worker.gone) delete f.bodies![id];
        if (more.elsewhere) (body.entries[1].payload as Frame) = { desks: { rows: [], from: 0, total: 0, cards: 0, need: 0, elsewhere: more.elsewhere } };
        return structuredClone(body) as T;
      }
      if (method === "action" && p?.method === "desk.open") {
        const q = p.params as { desk: string; by: string };
        acks[q.by] = q.desk;
        worker.viewed = [q.desk, ...worker.viewed.filter((x) => x !== q.desk)];
        worker.gone = worker.gone.filter((x) => x !== q.desk);
      }
      if (method === "action" && p?.method === "desk.set") {
        const q = p.params as { desk: string; enabled: boolean };
        on = [...on.filter((d) => d !== q.desk), ...(q.enabled ? [q.desk] : [])];
      }
      if (method === "action" && p?.method === "focus") {
        const q = p.params as { key: string; desk: string };
        if (q.desk === "review") bodies.review.focus = structuredClone(REVIEW_FULL[q.key]) ?? null;
        else bodies.build.focus = structuredClone(FULL[q.key]) ?? null;
      }
      return null as T;
    },
    subscribe(l) {
      push = l;
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "desks", link: o.link === "all" ? null : (o.link ?? o.desk ?? "build") });
      return () => {};
    },
  };
  const store = createDeskStore(bridge, 60_000);
  render(<App store={store} />);
  return { calls, store, worker, bodies, more, push: (e: string, data: unknown) => push(e, data), user: userEvent.setup() };
}

const actionsOf = (calls: Call[], m: string) =>
  calls.filter((c) => c.method === "action" && c.params?.method === m).map((c) => c.params!.params as Record<string, unknown>);

describe("one page for every desk", () => {
  it("a link opens its desk and item, whichever desk the worker showed; actions name the desk", async () => {
    const t = twoDesks({ link: "review.acme~widgets~m19" });
    expect(await screen.findByRole("heading", { name: "Review desk", level: 1 })).toBeTruthy();
    expect(await main().findByText(REVIEW_FULL[RM].title!)).toBeTruthy();
    expect(actionsOf(t.calls, "desk.open")).toEqual([{ desk: "review", by: expect.stringMatching(/\.1$/) }]);
    expect(actionsOf(t.calls, "focus")).toContainEqual({ key: RM, desk: "review" });
    expect(screen.queryByText(FULL.w4.title!)).toBeNull();
  });

  /** the tab the page gave aoe's header, and a click on it there */
  const tab = (t: ReturnType<typeof twoDesks>, name: RegExp) => {
    const { tabs, selected } = t.calls.findLast((c) => c.method === "header.tabs")!.params as { tabs: Tab[]; selected: string };
    const { id } = tabs.find((x) => name.test(x.label || x.title))!;
    return { selected: id === selected, click: () => act(async () => t.push("tab", { id })) };
  };

  it("each tab says what its desk needs and opens it in one click, at once, and the reply typed on the other stays", async () => {
    const t = twoDesks({});
    await main().findByRole("button", { name: "Reply" });
    const box = await replyBox();
    await t.user.type(box, "half a thought");
    expect(tab(t, /Build desk, 5 need you/).selected).toBe(true);
    await tab(t, /Review desk, \d need/).click();
    expect(await screen.findByRole("heading", { name: "Review desk", level: 1 })).toBeTruthy();
    expect(screen.queryByText("Loading…")).toBeNull(); // sent along with the first
    expect(screen.queryByDisplayValue("half a thought")).toBeNull();
    await tab(t, /Build desk/).click();
    expect(await screen.findByDisplayValue("half a thought")).toBeTruthy();
    expect(actionsOf(t.calls, "desk.open").map((a) => a.desk)).toEqual(["build", "review", "build"]);
  });

  it("another window on another desk changes nothing here; the worker is told again only when it lost this page", async () => {
    const now = vi.spyOn(Date, "now");
    try {
      const t = twoDesks({});
      await screen.findByRole("heading", { name: "Build desk", level: 1 });
      const asked = () => actionsOf(t.calls, "desk.open").length;
      t.worker.viewed = ["review", "build"];
      await act(() => t.store.poll());
      expect([asked(), screen.getByRole("heading", { level: 1 }).textContent]).toEqual([1, "Build desk"]);
      t.worker.viewed = ["review"]; // it restarted
      t.worker.gone = ["build"]; // or has no room
      await act(() => t.store.poll());
      expect(asked()).toBe(1); // not at once: two pages would take it from each other at every poll
      expect(main().getByText(FULL.w1.title!)).toBeTruthy(); // and what it had stays
      now.mockReturnValue(Date.now() + ASK_MS + 1);
      await act(() => t.store.poll());
      expect(asked()).toBe(2);
      await act(() => t.store.poll());
      expect([asked(), t.worker.viewed[0]]).toEqual([2, "build"]);
    } finally {
      now.mockRestore();
    }
  });

  const waits = () => within(screen.getByRole("navigation", { name: "What waits" }));
  const all = () => within(screen.getByRole("main", { name: "All desks" }));

  it("a job of the open card leaves All's list where the maintainer scrolled it", async () => {
    const t = twoDesks({ link: "all" });
    t.more.progress = { build: { rows: [{ key: "w2", title: FULL.w2.title!, you: true, open: true, status: "You asked" }] } };
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    try {
      const list = within(await screen.findByRole("list", { name: "Needs you" })).getAllByRole("button");
      await t.user.click(list.find((b) => b.dataset.key === "build:w2")!);
      await act(() => t.store.poll());
      expect(waits().getAllByRole("button", { current: true })).toHaveLength(2); // the card and its job
      scroll.mockClear();
      await tab(t, /Review desk/).click();
      await tab(t, /All desks/).click();
      await t.user.click(waits().getAllByRole("button").find((b) => b.dataset.key === "build:w2")!);
      expect(scroll.mock.contexts.filter((x) => !(x as HTMLElement).dataset.key)).toEqual([]);
    } finally {
      delete (Element.prototype as Partial<Element>).scrollIntoView;
    }
  });

  it("All beside its cards: a card opens there as on its desk, and after an answer the next one, whatever desk it is from", async () => {
    const t = twoDesks({ link: "all" });
    const list = within(await screen.findByRole("list", { name: "Needs you" })).getAllByRole("button");
    expect(list.length).toBe(7);
    await t.user.click(list.find((b) => b.dataset.key === "build:w2")!);
    expect(tab(t, /All desks/).selected).toBe(true);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("All desks");
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy();
    expect(waits().getAllByRole("button", { current: true }).map((b) => b.dataset.key)).toEqual(["build:w2"]);
    expect(actionsOf(t.calls, "focus")).toContainEqual({ key: "w2", desk: "build" });
    await t.user.type(await replyBox(), "half a thought{ArrowDown}{Escape}");
    expect(main().getByDisplayValue("half a thought")).toBeTruthy(); // keys in a box are the box's
    // the same draft on its desk, and again on All
    await tab(t, /Build desk/).click();
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Build desk");
    await tab(t, /All desks/).click();
    expect(waits().getAllByRole("button", { current: true }).map((b) => b.dataset.key)).toEqual([list[0].dataset.key]); // from the top again
    await t.user.click(waits().getAllByRole("button").find((b) => b.dataset.key === "build:w2")!);
    expect(await main().findByDisplayValue("half a thought")).toBeTruthy();
    await t.user.click(main().getByRole("button", { name: FULL.w2.card!.buttons!.find((b) => b.rec)!.label }));
    const build = t.bodies.build.items!.find((x) => x.key === "w2")!;
    Object.assign(build, { state: "answered", group: "wait", updatedAt: "2026-12-10T15:00:00Z" });
    t.bodies.build.ctx!.rev! += 1;
    await act(() => t.store.poll());
    const now = waits().getAllByRole("button", { current: true });
    expect([now.length, now[0].dataset.key !== "build:w2", tab(t, /All desks/).selected]).toEqual([1, true, true]);
    const said = screen.getAllByRole("status").map((x) => x.textContent!).find((x) => x.startsWith("Next card: "))!;
    expect(main().getByRole("article").getAttribute("aria-label")).toContain(said.slice("Next card: ".length));
    expect(screen.queryByText(/^Sent to the/)).toBeNull();
  });

  it("the next card and its Undo take no second press at once, but u does, and brings the first card back", async () => {
    const t = twoDesks({ link: "all" });
    const list = within(await screen.findByRole("list", { name: "Needs you" })).getAllByRole("button");
    await t.user.click(list.find((b) => b.dataset.key === "build:w2")!);
    await t.user.click(await main().findByRole("button", { name: FULL.w2.card!.buttons!.find((b) => b.rec)!.label }));
    Object.assign(t.bodies.build.items!.find((x) => x.key === "w2")!, { state: "answered", group: "wait", holdMs: 60_000, updatedAt: "2026-12-10T15:00:00Z" });
    t.bodies.build.ctx!.rev! += 1;
    await act(() => t.store.poll());
    expect(main().queryByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }), { detail: 1 });
    expect(actionsOf(t.calls, "undo")).toEqual([]);
    fireEvent.change(main().getByRole("textbox", { name: /Reply/ }), { target: { value: "Looks right" } });
    fireEvent.keyDown(document.body, { key: "Enter", ctrlKey: true });
    expect(actionsOf(t.calls, "answer")).toHaveLength(1);
    // read out, and still there once another card is open
    fireEvent.keyDown(document.body, { key: "ArrowDown" });
    expect(screen.getAllByRole("status").map((x) => x.textContent)).toContain("You answered #52: Approve plan, U to undo");
    fireEvent.keyDown(document.body, { key: "u" });
    expect(actionsOf(t.calls, "undo")).toMatchObject([{ key: "w2", desk: "build" }]);
    expect(main().queryByText(/^You answered/)).toBeNull(); // the form at once, before the worker's word
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy();
    expect(tab(t, /All desks/).selected).toBe(true);
  });

  it("the last answer: the overview takes no second press at once, and its Undo brings the card back on All", async () => {
    const t = twoDesks({ link: "all", calm: true });
    const w2 = structuredClone(deskPayload().items!.find((x) => x.key === "w2")!);
    const push = async (change: object) => {
      Object.assign(w2, change);
      t.bodies.build.items = [w2, ...t.bodies.build.items!.filter((x) => x.key !== "w2")];
      t.bodies.build.ctx!.rev! += 1;
      await act(() => t.store.poll());
    };
    const still = () => document.getElementById("desk")!.classList.contains("pointer-events-none");
    await screen.findByText("Nothing needs you");
    await push({});
    await t.user.click(waits().getAllByRole("button").find((b) => b.dataset.key === "build:w2")!); // opened by hand its buttons work at once
    await t.user.click(await main().findByRole("button", { name: FULL.w2.card!.buttons!.find((b) => b.rec)!.label }));
    await push({ state: "answered", group: "wait", holdMs: 60_000, updatedAt: "2026-12-10T15:00:00Z" });
    expect(screen.getByText("Nothing needs you")).toBeTruthy();
    expect(still()).toBe(true);
    await waitFor(() => expect(still()).toBe(false));
    await t.user.click(screen.getByRole("button", { name: "Undo" }));
    expect(actionsOf(t.calls, "undo")).toMatchObject([{ key: "w2", desk: "build" }]);
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy();
    expect(tab(t, /All desks/).selected).toBe(true);
    // a card that goes by itself, on its desk's page, holds nothing back
    await push({ state: "open", group: "need", holdMs: undefined, updatedAt: "2026-12-10T15:30:00Z" });
    await tab(t, /Build desk/).click();
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy();
    await push({ state: "done", group: "done", holdMs: undefined, updatedAt: "2026-12-10T16:00:00Z" });
    expect([t.store.get().armed?.key, still()]).toEqual(["home", false]);
  });

  it("a phone: while the next card's desk is still to come there is one Undo", async () => {
    onPhone();
    const t = twoDesks({ link: "review" });
    Object.defineProperty(t.worker, "gone", { get: () => ["build"], set: () => {} }); // the worker has not made its body yet
    await act(() => t.store.poll());
    const [first, last] = t.bodies.review.items!;
    act(() => t.store.dispatch({ type: "card", desk: "review", key: first.key, fromAll: true }));
    await t.user.click(await main().findByRole("button", { name: REVIEW_FULL[first.key].card!.buttons!.find((b) => b.rec)!.label }));
    for (const it of [first, last]) Object.assign(it, { state: "answered", group: "wait", holdMs: 60_000, updatedAt: "2026-12-10T15:00:00Z" });
    t.bodies.review.ctx!.rev! += 1;
    await act(() => t.store.poll());
    expect(main().getByText("Loading…")).toBeTruthy();
    expect(document.querySelectorAll("[data-given]")).toHaveLength(1);
  });

  it("All opens the longest waiting card by itself; Escape leaves it", async () => {
    const t = twoDesks({ link: "all" });
    await screen.findByRole("list", { name: "Needs you" });
    const open = () => waits().getAllByRole("button", { current: true }).map((b) => b.dataset.key);
    const q = t.store.get().waiting.map((c) => `${c.desk}:${c.key}`);
    expect(open()).toEqual([q[0]]);
    expect(screen.queryByRole("main", { name: "All desks" })).toBeNull();
    await t.user.keyboard("{ArrowDown}{Escape}1");
    expect(open()).toEqual([q[1]]);
    expect(t.store.get().asking).toBeNull(); // nor does a box wait for the last answer
    expect(screen.queryByRole("textbox", { name: /question/ })).toBeNull(); // the digits are the desks' while they are listed
  });

  it("a card that comes leaves a question and a message being written alone", async () => {
    const t = twoDesks({ link: "all", calm: true });
    await t.user.click(await screen.findByRole("button", { name: "Ask the Build orchestrator" }));
    await t.user.keyboard("Half a qu");
    const card = structuredClone(deskPayload().items!.find((x) => x.key === "w2")!);
    t.bodies.build.items!.push(card);
    t.bodies.build.ctx!.rev! += 1;
    await act(() => t.store.poll());
    expect(within(screen.getByRole("list", { name: "Needs you" })).getAllByRole("listitem")).toHaveLength(1);
    await t.user.keyboard("estion{Control>}{Enter}{/Control}");
    expect(actionsOf(t.calls, "ask")).toMatchObject([{ desk: "build", text: "Half a question" }]);
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy(); // sent: now it opens

    cleanup();
    const m = twoDesks({ link: "all", calm: true });
    await m.user.click(await screen.findByRole("button", { name: "More for all desks" }));
    await m.user.click(screen.getByRole("menuitem", { name: "Message all desks" }));
    await m.user.click(screen.getByRole("checkbox", { name: /Review desk/ }));
    await m.user.type(screen.getByRole("textbox"), "Keep ");
    m.bodies.build.items!.push(structuredClone(card));
    m.bodies.build.ctx!.rev! += 1;
    await act(() => m.store.poll());
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy();
    await m.user.keyboard("plans short{Control>}{Enter}{/Control}");
    expect(actionsOf(m.calls, "desks.message")).toMatchObject([{ text: "Keep plans short", desks: ["build"] }]);
    expect(actionsOf(m.calls, "answer")).toEqual([]);
  });

  it("All: what became of a question to the open card's desk is said over the card", async () => {
    const t = twoDesks({ link: "all" });
    t.more.refuseAsk = "the plugin is restarting";
    await screen.findByRole("button", { name: /^Ask about this card/ });
    const send = () => act(() => t.store.askDesk("build", "What waits?").then(() => {}));
    await send();
    expect(screen.getByRole("alert").textContent).toContain("the plugin is restarting");
    t.more.refuseAsk = undefined;
    await send();
    expect(screen.getAllByRole("status").map((x) => x.textContent)).toContain("Sent.");
    t.bodies.build.ctx = { ...t.bodies.build.ctx, msgs: { "ask:": "Questions go through a signed-in dashboard." } };
    await act(() => t.store.poll());
    expect(screen.getByRole("alert").textContent).toContain("signed-in");
  });

  it("All: a question that its desk refuses once another desk's card has opened is still said, with the desk's name", async () => {
    const t = twoDesks({ link: "all", calm: true });
    await t.user.click(await screen.findByRole("button", { name: "Ask the Review orchestrator" }));
    await t.user.keyboard("What waits?");
    t.bodies.build.items!.push(structuredClone(deskPayload().items!.find((x) => x.key === "w2")!));
    t.bodies.build.ctx!.rev! += 1;
    await act(() => t.store.poll());
    await t.user.keyboard("{Control>}{Enter}{/Control}");
    expect(await main().findByRole("article", { name: new RegExp(FULL.w2.title!) })).toBeTruthy();
    t.bodies.review.ctx = { ...t.bodies.review.ctx, msgs: { "ask:": "Questions go through a signed-in dashboard." } };
    await act(() => t.store.poll());
    expect(screen.getByRole("alert").textContent).toBe("Review orchestrator: Questions go through a signed-in dashboard.");
  });

  it("All with nothing waiting: each desk with its lines, what was cut, and what it finished today; its name opens it", async () => {
    const t = twoDesks({ link: "all", calm: true });
    t.more.progress = {
      build: { rows: [{ key: "w8", num: 31, title: "Plugin config format", status: "Build", at: new Date(Date.now() - 8 * 60_000).toISOString(), live: true }, { key: "w9", title: "Docs", left: true, status: "Left for now", asked: "2025-11-23T12:00:00Z" }], done: { n: 4, rows: [{ key: "w11", title: "A", result: "merged" }, { key: "b", title: "B" }] } },
    };
    t.more.way = { build: 5, review: 2 };
    await act(() => t.store.poll());
    const box = (name: string) => within(screen.getByRole("region", { name }));
    const lines = within(box("Build desk").getByRole("list", { name: "Jobs" })).getAllByRole("listitem").map((x) => x.textContent);
    expect(lines).toEqual(["Its session works: #31Plugin config formatBuild · 8m", "DocsLeft for now · asked 23 Nov", "+4 more"]);
    expect(box("Build desk").queryByRole("list", { name: "Done today" })).toBeNull();
    await t.user.click(box("Build desk").getByRole("button", { name: "4 done today" }));
    expect(within(box("Build desk").getByRole("list", { name: "Done today" })).getAllByRole("listitem").map((x) => x.textContent)).toEqual(["Amerged", "B", "+2 more on the desk"]);
    expect(box("Review desk").getByRole("listitem").textContent).toBe("2 in progress"); // no room for a line of it
    expect(all().getByRole("heading", { name: "Desks" })).toBeTruthy();
    expect(all().getByText("Nothing needs you")).toBeTruthy();
    await t.user.click(box("Review desk").getByRole("button", { name: /Review desk/ }));
    expect(await screen.findByRole("heading", { name: "Review desk", level: 1 })).toBeTruthy();
  });

  const askAll = (name: string) => screen.queryByRole("button", { name: `Ask the ${name} orchestrator` });
  const deskBox = (name: string) => within(screen.getByRole("region", { name: `${name} desk` }));

  it("All: a desk is asked by its button and its key, one box at a time; the question goes to that desk", async () => {
    const t = twoDesks({ link: "all", calm: true });
    await screen.findByRole("button", { name: "Ask the Review orchestrator" });
    expect(askAll("Review")!.getAttribute("aria-keyshortcuts")).toBe("2");
    await t.user.keyboard("1");
    expect(document.activeElement).toBe(deskBox("Build").getByRole("textbox"));
    await t.user.keyboard("Not sent{Escape}{Control>}2{/Control}3");
    expect(screen.queryByRole("textbox")).toBeNull();
    await t.user.click(askAll("Review")!);
    await t.user.keyboard("What waits on 2?{Control>}{Enter}{/Control}");
    expect(actionsOf(t.calls, "ask")).toEqual([{ desk: "review", text: "What waits on 2?", id: expect.any(String) }]);
    expect(screen.queryByRole("textbox")).toBeNull();
    const said = deskBox("Review").getByRole("status");
    expect([said.textContent, said.className]).toEqual(["Sent.", "sr-only"]); // for a screen reader alone
    expect(deskBox("Build").queryByRole("status")).toBeNull();
    await t.user.click(askAll("Review")!);
    expect((deskBox("Review").getByRole("textbox") as HTMLTextAreaElement).value).toBe("");
    await t.user.click(askAll("Build")!);
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
    expect((deskBox("Build").getByRole("textbox") as HTMLTextAreaElement).value).toBe("Not sent");
    expect(t.calls.filter((c) => c.method === "openSession")).toEqual([]);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("All desks");
  });

  it("All: what a question waits for stays in sight until its own row is there, also past the time it is said elsewhere", async () => {
    const t = twoDesks({ link: "all", calm: true });
    const you = (key: string) => ({ key, title: "What waits?", you: true, status: "You asked · answering", at: new Date().toISOString() });
    t.more.state = { review: "paused" };
    t.more.progress = { review: { rows: [you("m1")] } }; // an earlier one
    await act(() => t.store.poll());
    await screen.findByRole("button", { name: "Ask the Review orchestrator" });
    vi.useFakeTimers();
    try {
      await act(() => t.store.askDesk("review", "What waits?").then(() => {}));
      const seen = () => deskBox("Review").queryAllByRole("status").map((x) => !x.classList.contains("sr-only"));
      expect(seen()).toEqual([true]);
      await act(() => vi.advanceTimersByTimeAsync(20_000)); // the list is full: no row of it
      expect(seen()).toEqual([true]);
      t.more.progress = { review: { rows: [you("m2"), you("m1")] } };
      await act(() => t.store.poll());
      expect(seen()).toEqual([true]);
      await act(() => vi.advanceTimersByTimeAsync(2000));
      expect(seen()).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("All with nothing waiting: a question's row is there right after it was sent, not at the next regular look", async () => {
    const t = twoDesks({ link: "all", calm: true });
    await screen.findByRole("button", { name: "Ask the Review orchestrator" });
    vi.useFakeTimers();
    try {
      t.more.progress = { review: { rows: [{ key: "m1", title: "What waits?", you: true, status: "You asked · answering", at: new Date().toISOString() }] } };
      await act(() => t.store.askDesk("review", "What waits?").then(() => {}));
      expect(deskBox("Review").queryByText("What waits?")).toBeNull();
      await act(() => vi.advanceTimersByTimeAsync(200));
      expect(deskBox("Review").getByText("What waits?")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("All: a question that did not go says why and keeps its text, also when the desk refused it", async () => {
    const t = twoDesks({ link: "all", calm: true });
    t.more.refuseAsk = "the plugin is restarting";
    await t.user.click(await screen.findByRole("button", { name: "Ask the Review orchestrator" }));
    await t.user.keyboard("What waits?");
    await t.user.click(deskBox("Review").getByRole("button", { name: "Send" }));
    expect(deskBox("Review").getByRole("alert").textContent).toContain("the plugin is restarting");
    const text = () => (deskBox("Review").getByRole("textbox") as HTMLTextAreaElement).value;
    expect(text()).toBe("What waits?");
    t.more.refuseAsk = undefined;
    await t.user.click(deskBox("Review").getByRole("button", { name: "Send" }));
    expect(deskBox("Review").queryByRole("textbox")).toBeNull();
    t.bodies.review.ctx = { ...t.bodies.review.ctx, msgs: { "ask:": "Questions go through a signed-in dashboard." } };
    await act(() => t.store.poll());
    expect(deskBox("Review").getByRole("alert").textContent).toContain("signed-in");
    expect(deskBox("Review").queryByRole("status")).toBeNull();
    await t.user.click(askAll("Review")!);
    expect(text()).toBe("What waits?");
  });

  it("All: a question to a paused desk says that it waits", async () => {
    const t = twoDesks({ link: "all", calm: true });
    t.more.state = { review: "paused" };
    await act(() => t.store.poll());
    await t.user.click(await screen.findByRole("button", { name: "Ask the Review orchestrator" }));
    await t.user.keyboard("What waits?{Control>}{Enter}{/Control}");
    expect(deskBox("Review").getByRole("status").textContent).toBe("Sent. The desk is paused: your question waits until you resume it.");
  });

  it("All: a desk that is off or not set up takes no question, also by its key", async () => {
    const t = twoDesks({ link: "all", on: ["review"], calm: true });
    t.more.state = { review: "setup" };
    await act(() => t.store.poll());
    expect([askAll("Review"), askAll("Build")]).toEqual([null, null]);
    await t.user.keyboard("12");
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(t.calls.filter((c) => c.method === "openSession")).toEqual([]);
  });

  describe("All on a phone", () => {
    beforeEach(() => {
      onPhone();
    });
    afterEach(() => void vi.unstubAllGlobals());
    it.each([
      ["paused", ["Ask", "Orchestrator"]],
      ["waits", ["Ask", "Orchestrator"]],
      ["stopped", ["Ask", "Retry"]],
      ["setup", ["Set up"]],
      ["off", []],
    ] as const)("a desk that is %s has its name, Ask and the way to its orchestrator", async (state, has) => {
      const t = twoDesks({ link: "all" });
      t.more.state = { review: state };
      await act(() => t.store.poll());
      await t.user.click(await screen.findByRole("button", { name: "Show the Review desk" })); // many cards wait
      const texts = deskBox("Review").getAllByRole("button").map((b) => b.textContent);
      expect(texts.slice(1).filter(Boolean)).toEqual(has);
    });
  });

  it("the desk's page: a pause that failed says so, and what is typed as its name outlives an update and another card", async () => {
    const t = twoDesks({});
    t.more.refusePause = "no answer";
    await deskPage(t.user);
    await t.user.click(thisDesk().getByRole("button", { name: "Pause" }));
    expect(await thisDesk().findByText(/Could not send that/)).toBeTruthy();
    await t.user.click(thisDesk().getByRole("button", { name: /^Name/ }));
    const name = () => thisDesk().getByRole("textbox", { name: "Another name for the Build desk" }) as HTMLInputElement;
    await t.user.clear(name());
    await t.user.type(name(), "Work");
    t.bodies.build.ctx!.rev! += 1;
    await act(() => t.store.poll());
    expect(name().value).toBe("Work");
    await t.user.click(row("w2"));
    expect(unsent(t.store.get())).toBe(true); // the page does not load a new version meanwhile
    await deskPage(t.user);
    expect(name().value).toBe("Work");
    await t.user.keyboard("{Escape}");
    expect(thisDesk().queryByRole("textbox", { name: "Another name for the Build desk" })).toBeNull();
    expect(unsent(t.store.get())).toBe(false);
  });

  it("a change to a desk that is not answered yet keeps its text when another desk is opened", async () => {
    const t = twoDesks({});
    const edits = () => (t.store.get().desk === "build" ? t.store.get() : t.store.get().kept.build);
    await screen.findByRole("button", { name: /^Desk status/ });
    act(() => t.store.dispatch({ type: "draft", key: "edit:build", text: "Add a stage." }));
    let sent: Promise<boolean>;
    act(() => void (sent = t.store.changeDesks("design.start", { note: "Add a stage." }, "build")));
    act(() => t.store.openDesk("review"));
    await act(async () => expect(await sent).toBe(false));
    expect(edits()!.drafts!["edit:build"]).toBe("Add a stage.");
    expect(edits()!.busy!.manage).toBeUndefined();
  });

  it("Fold closes the box for a question too, and what was typed stays", async () => {
    vi.stubGlobal("matchMedia", (q: string) => ({ matches: q === STACK, addEventListener: () => {}, removeEventListener: () => {} }));
    try {
      const t = twoDesks({ link: "all" });
      await screen.findByRole("button", { name: "Show the Review desk" });
      await t.user.keyboard("2");
      await t.user.type(deskBox("Review").getByRole("textbox"), "Half a thought");
      await t.user.click(screen.getByRole("button", { name: "Fold the Review desk" }));
      expect(deskBox("Review").queryByRole("textbox")).toBeNull();
      await t.user.keyboard("2");
      expect((deskBox("Review").getByRole("textbox") as HTMLTextAreaElement).value).toBe("Half a thought");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("a hidden page asks for nothing", async () => {
    const hidden = vi.spyOn(document, "hidden", "get").mockReturnValue(true);
    const now = vi.spyOn(Date, "now");
    try {
      const t = twoDesks({});
      await screen.findByRole("heading", { name: "Build desk", level: 1 });
      t.worker.viewed = ["review"];
      now.mockReturnValue(Date.now() + ASK_MS + 1);
      await act(() => t.store.poll());
      expect(actionsOf(t.calls, "desk.open")).toHaveLength(1);
      hidden.mockReturnValue(false);
      await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
      expect(actionsOf(t.calls, "desk.open")).toHaveLength(2);
    } finally {
      hidden.mockRestore();
      now.mockRestore();
    }
  });

  it("a desk that is off: Turn on sends desk.set, and the desk is back", async () => {
    const t = twoDesks({ desk: "review", on: ["build"] });
    const off = within(await screen.findByRole("main", { name: "Desk off" }));
    expect(off.getByText("The Review desk is off. Its data is kept.")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Review desk", level: 1 })).toBeTruthy();
    expect(screen.queryByRole("navigation", { name: "Cards" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Instructions/ })).toBeNull();
    expect(actionsOf(t.calls, "focus")).toEqual([]);
    await t.user.click(off.getByRole("button", { name: "Turn on" }));
    expect(actionsOf(t.calls, "desk.set")).toEqual([{ desk: "review", enabled: true }]);
    expect(await screen.findByRole("navigation", { name: "Cards" })).toBeTruthy();
    expect(screen.queryByRole("main", { name: "Desk off" })).toBeNull();
  });

  it("Turn off is on the desk's page, asks first, and leaves the desk off", async () => {
    const t = twoDesks({});
    await deskPage(t.user);
    await t.user.click(thisDesk().getByRole("button", { name: "Turn off" }));
    expect(thisDesk().getByText(/Turn the Build desk off\?/)).toBeTruthy();
    await t.user.click(thisDesk().getByRole("button", { name: "Cancel" }));
    expect(actionsOf(t.calls, "desk.set")).toEqual([]);
    await t.user.click(thisDesk().getByRole("button", { name: "Turn off" }));
    await t.user.click(thisDesk().getByRole("button", { name: "Turn off" }));
    expect(actionsOf(t.calls, "desk.set")).toEqual([{ desk: "build", enabled: false }]);
    const off = within(await screen.findByRole("main", { name: "Desk off" }));
    await t.user.click(off.getByRole("button", { name: "Turn on" }));
    await screen.findByRole("navigation", { name: "Cards" });
    expect(screen.queryByRole("main", { name: "This desk" })).toBeNull(); // on its cards
  });

  it("a desk held back says why, with Turn on only when that can help", async () => {
    twoDesks({ desk: "review", on: ["build"], off: { why: "/d/definition.json can't be used: it is cut short.", turnOn: false } });
    const off = within(await screen.findByRole("main", { name: "Desk off" }));
    expect(off.getByText("The Review desk has not started. /d/definition.json can't be used: it is cut short.")).toBeTruthy();
    expect(off.queryByRole("button")).toBeNull();
  });

  it("says only that the desks run in another aoe, and shows them once they are here", async () => {
    const t = twoDesks({});
    await screen.findByRole("navigation", { name: "Cards" });
    t.more.elsewhere = "Desks is already running in another aoe.";
    await act(() => t.store.poll());
    expect(screen.getByText("Desks is already running in another aoe.")).toBeTruthy();
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    t.more.elsewhere = undefined;
    await act(() => t.store.poll());
    expect(screen.getByRole("heading", { name: "Build desk", level: 1 })).toBeTruthy();
    expect(screen.getByRole("navigation", { name: "Cards" })).toBeTruthy();
  });

  it("a refused Turn on says why", async () => {
    twoDesks({ desk: "review", on: ["build"], off: { msg: "Refused: the dashboard is read-only.", msgAt: 1 } });
    const off = within(await screen.findByRole("main", { name: "Desk off" }));
    expect(off.getByText("Refused: the dashboard is read-only.")).toBeTruthy();
    expect(off.getByRole("button", { name: "Turn on" })).toBeTruthy();
  });
});

describe("the active card's session panes", () => {
  it("keeps A's panes when a later poll has B in focus and A in details, and keeps asking on the timer", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      // page 1 opens A (w1) from its link and focuses it once
      const p = deskPayload(null, 1, "idle", ["w1", "w2"]);
      const t = await setup(p, { link: "w1" });
      await act(() => t.store.poll());
      await waitFor(() => expect(t.store.get().payload?.focus?.key).toBe("w1"));
      // the worker's answer to that focus: A in full, with its pane names
      p.focus = { ...structuredClone(FULL.w1), panes: ["diff", "terminal"] };
      await act(() => t.store.poll());
      fireEvent.click(main().getByRole("button", { name: "Context" }));
      const region = () => within(main().getByRole("region", { name: "Session panes" }));
      await waitFor(() => expect(region().getByRole("tab", { name: "Diff" })).toBeTruthy());
      const asks = () =>
        t.calls
          .filter((c) => c.method === "request" && (c.params as { name?: string })?.name === "desks.panes")
          .map((c) => (c.params as { params: { key: string } }).params.key);
      expect(asks()).toEqual(["w1"]);

      // page 2 focuses B (w2): a later poll on page 1 has B in focus and A in details, with its pane names
      const next = deskPayload("w2", 2, "idle", ["w1", "w2"]);
      next.focus = structuredClone(FULL.w2);
      next.details = { w1: { ...structuredClone(FULL.w1), panes: ["diff", "terminal"] } };
      Object.assign(p, next);
      await act(() => t.store.poll());
      expect(t.store.get().payload?.focus?.key).toBe("w2");
      expect(fullOf(t.store.get(), "w1")?.panes).toEqual(["diff", "terminal"]);
      expect(main().getByText(FULL.w1.title!)).toBeTruthy(); // A is still the open card
      expect(region().getByRole("tab", { name: "Diff" })).toBeTruthy();
      expect(region().getByRole("tab", { name: "Terminal" })).toBeTruthy();

      // the panes request keeps running on its timer while A stays selected
      await act(() => vi.advanceTimersByTimeAsync(10_000));
      expect(asks()).toEqual(["w1", "w1"]);
    } finally {
      vi.useRealTimers();
    }
  });
});
