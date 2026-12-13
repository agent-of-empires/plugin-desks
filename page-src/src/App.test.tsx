import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { deskPayload, FULL, indexPayload, MEDIA, payloadFor, PLUGIN, REVIEW_FULL, reviewPayload, RM, uiBody } from "../harness/fixtures";
import App from "./App";
import type { Bridge, Listener } from "./bridge";
import { createDeskStore } from "./store";
import type { Payload } from "./types";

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
      if (method === "plugins.uiState") return uiBody(indexPayload({ build: payload }, { on: ["build"] }), { build: payload }) as T;
      if (method === "action" && p?.method === "focus") {
        const key = (p.params as { key: string }).key;
        payload.focus = FULL[key] ? structuredClone(FULL[key]) : null;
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
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "build", link: null, ...ctx });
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
      return rest;
    });

const setup = async (payload: Payload, ctx?: Record<string, unknown>) => {
  const f = fakeBridge(payload, ctx);
  const store = createDeskStore(f.bridge, 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Build desk", level: 1 });
  return { ...f, store, user: userEvent.setup() };
};

describe("App", () => {
  it("titles the page from the desk schema and opens the first that needs you", async () => {
    const t = await setup(deskPayload());
    expect(await main().findByText(FULL.w4.title!)).toBeTruthy();
    expect(sent(t.calls, "focus")).toContainEqual({ key: "w4" });
  });

  it("groups the list, In progress by stage with set aside last", async () => {
    await setup(deskPayload());
    const need = within(screen.getByRole("region", { name: "Needs you" }));
    expect(need.getAllByRole("button").length).toBe(6); // the fold and five rows
    const wait = within(screen.getByRole("region", { name: "In progress" }));
    expect(wait.getAllByRole("group").map((g) => g.getAttribute("aria-label"))).toEqual(["Idea", "Build", "Review", "Set aside"]);
    // Done starts folded
    const done = screen.getByRole("region", { name: "Done" });
    expect(within(done).getByRole("button", { name: /Done/ }).getAttribute("aria-expanded")).toBe("false");
  });

  it("shows a row's ref, title, author, stage, state chip and note", async () => {
    await setup(deskPayload());
    const row = screen.getAllByRole("button").find((b) => b.getAttribute("data-key") === "w4")!;
    expect(within(row).getByText("widgets#21")).toBeTruthy();
    expect(within(row).getByText("Failed")).toBeTruthy();
    expect(within(row).getByText("Open PR")).toBeTruthy();
    expect(within(row).getByText(FULL.w4.note!)).toBeTruthy();
    const w6 = screen.getAllByRole("button").find((b) => b.getAttribute("data-key") === "w6")!;
    expect(within(w6).getByText("Queued")).toBeTruthy();
    const w1 = screen.getAllByRole("button").find((b) => b.getAttribute("data-key") === "w1")!;
    expect(within(w1).getByText("grace")).toBeTruthy();
    const w8 = screen.getAllByRole("button").find((b) => b.getAttribute("data-key") === "w8")!;
    expect(within(w8).getByText("w8")).toBeTruthy();
  });

  it("shows the failed card's refusal verbatim, its shown texts and history", async () => {
    const t = await setup(deskPayload(), { link: "w4" });
    await act(() => t.store.poll());
    expect(await main().findByText(FULL.w4.result!)).toBeTruthy();
    expect(main().getByRole("region", { name: "Title" }).textContent).toContain("Capture tmux scrollback in 4 KiB chunks");
    expect(within(main().getByRole("region", { name: "Description" })).getByText("4 KiB chunks").tagName).toBe("STRONG");
    expect(main().getByText("9f8e7d6")).toBeTruthy();
    await t.user.click(main().getByText("History"));
    expect(main().getByText("· Demo ok")).toBeTruthy();
  });

  it("a click sends decide with the card version, the ticks and the note", async () => {
    const t = await setup(deskPayload(), { link: "w1" });
    await act(() => t.store.poll());
    await main().findByText(/three steps/);
    await t.user.click(main().getByRole("checkbox", { name: /docs page/ }));
    await t.user.click(main().getByRole("button", { name: "Add a note" }));
    await t.user.type(main().getByRole("textbox", { name: "Note on widgets#52" }), "Fine by me");
    await t.user.click(main().getByRole("button", { name: "Approve plan" }));
    expect(sent(t.calls, "decide").at(-1)).toEqual({
      key: "w1",
      action: "approve_plan",
      reason: "Fine by me",
      seen: { updatedAt: FULL.w1.updatedAt, head7: "" },
      ticks: ["t1", "t2"],
    });
  });

  it("the recommended button is first and filled, the aside ones under More", async () => {
    const t = await setup(deskPayload(), { link: "w1" });
    await act(() => t.store.poll());
    await main().findByText(/three steps/);
    const row = main().getAllByRole("button").filter((b) => b.closest("[data-row]"));
    expect(row[0].textContent).toBe("Approve plan");
    expect(row[0].getAttribute("data-primary")).toBe("true");
    expect(main().queryByRole("button", { name: "Drop" })).toBeNull();
    await t.user.click(main().getByRole("button", { name: "More" }));
    expect(screen.getByRole("menuitem", { name: "Drop" })).toBeTruthy();
  });

  it("a button that requires a note asks for it and opens the note box", async () => {
    const t = await setup(deskPayload(), { link: "w1" });
    await act(() => t.store.poll());
    await main().findByText(/three steps/);
    await t.user.click(main().getByRole("button", { name: "Send back with note" }));
    expect(main().getByText("Write your note first.")).toBeTruthy();
    expect(sent(t.calls, "decide")).toEqual([]);
    await waitFor(() => expect(document.activeElement?.getAttribute("data-note")).toBe("w1"));
  });

  it("choices show side by side with the pick marked; a choice button sends its choice", async () => {
    const t = await setup(deskPayload(), { link: "w2" });
    await act(() => t.store.poll());
    const opts = within(await main().findByRole("region", { name: "Options" }));
    expect(opts.getByText("Recommended").closest("[data-choice]")?.getAttribute("data-choice")).toBe("json");
    expect(main().getByRole("button", { name: "Pick Keep JSON" }).getAttribute("data-primary")).toBe("true");
    await t.user.click(main().getByRole("button", { name: "Pick Move to TOML" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ action: "pick", choice: "toml" });
  });

  it("a switch button stays off until its switch is on, and sends the switch", async () => {
    const t = await setup(deskPayload(), { link: "w5" });
    await act(() => t.store.poll());
    await main().findByText(/CODEOWNERS review/);
    // jsdom has no layout: every decide button fits in the row
    const admin = () => main().getByRole("button", { name: "Admin merge" }) as HTMLButtonElement;
    expect(admin().disabled).toBe(true);
    await t.user.click(main().getByRole("switch", { name: /Merge past branch protection/ }));
    expect(admin().disabled).toBe(false);
    await t.user.click(admin());
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ action: "merge_admin", switches: { merge_admin: true } });
  });

  it("media: data: images, a video's poster with its caption, link and why; no video element", async () => {
    const t = await setup(deskPayload(), { link: "w3" });
    await act(() => t.store.poll());
    const m = within(await main().findByRole("region", { name: "Images and videos" }));
    expect((m.getByRole("img", { name: "The sidebar after the third refresh" }) as HTMLImageElement).src).toMatch(/^data:image\/png/);
    expect(m.getByRole("img", { name: "A frame of Three refreshes" })).toBeTruthy();
    expect(m.getByText("the page cannot play video; open the recording")).toBeTruthy();
    expect(m.getByRole("button", { name: /Copy https:\/\/github.com\/user-attachments/ })).toBeTruthy();
    expect(m.getByText("trace.json")).toBeTruthy();
    expect(document.querySelector("video")).toBeNull();
  });

  it("a queued decision offers Undo, which sends undo", async () => {
    const t = await setup(deskPayload(), { link: "w6" });
    await act(() => t.store.poll());
    expect(await main().findByText("Queued: Post reply.")).toBeTruthy();
    await t.user.click(main().getByRole("button", { name: "Undo" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: "w6", action: "undo", reason: "" });
  });

  it("a set aside item offers Bring back", async () => {
    const t = await setup(deskPayload(), { link: "w10" });
    await act(() => t.store.poll());
    await t.user.click(await main().findByRole("button", { name: "Bring back" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: "w10", action: "bring_back" });
  });

  it("a card cut to fit refuses clicks and says to open the session", async () => {
    const p = deskPayload();
    const t = await setup(p, { link: "w1" });
    await act(() => t.store.poll());
    await main().findByText(/three steps/);
    p.focus = { ...structuredClone(FULL.w1), card: { ...FULL.w1.card!, cut: true } };
    p.ctx!.rev = 9;
    await act(() => t.store.poll());
    expect(main().getAllByText(/cut to fit the page; open the session to read it/).length).toBeGreaterThan(0);
    expect((main().getByRole("button", { name: "Approve plan" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("the New work box sends intake and shows the worker's answer", async () => {
    const p = deskPayload();
    const t = await setup(p);
    const box = screen.getByRole("textbox", { name: "New work" });
    expect(box.getAttribute("placeholder")).toBe("An idea, an issue number or an issue URL");
    await t.user.type(box, "Retry the sandbox pull");
    await t.user.click(screen.getByRole("button", { name: "Add" }));
    expect(sent(t.calls, "intake")).toEqual([{ text: "Retry the sandbox pull" }]);
    p.items!.push({ key: "w13", title: "Retry the sandbox pull", stage: "idea", state: "active" });
    p.ctx = { ...p.ctx, rev: 5, msgs: { intake: "Added w13; the orchestrator writes its card." }, msgAt: { intake: 1 } };
    await act(() => t.store.poll());
    expect(screen.getByText("Added w13; the orchestrator writes its card.")).toBeTruthy();
    expect((box as HTMLTextAreaElement).value).toBe("");
  });

  it("no New work box when the desk takes none", async () => {
    await setup(payloadFor("nointake"));
    expect(screen.queryByRole("textbox", { name: "New work" })).toBeNull();
  });

  it("warnings: a stopped orchestrator leads with Retry, then the rest", async () => {
    const t = await setup(payloadFor("warnings"));
    const w = within(screen.getByRole("region", { name: "Warnings" }));
    const items = w.getAllByRole("listitem").map((x) => x.textContent || "");
    expect(items[0]).toMatch(/Orchestrator stopped: create_failed/);
    expect(items.join("|")).toMatch(/GitHub read failed for acme\/widgets/);
    expect(items.join("|")).toMatch(/Disk low: 12 GB free, no new sessions/);
    await t.user.click(w.getByRole("button", { name: "Retry" }));
    expect(sent(t.calls, "orch.retry")).toEqual([{}]);
  });

  it("an empty desk opens on the home, calm", async () => {
    await setup(payloadFor("empty"));
    const home = within(screen.getByRole("main", { name: "Desk home" }));
    expect(home.getByRole("heading", { name: "Nothing needs you." })).toBeTruthy();
    expect(home.getByText(/Add new work in the box/)).toBeTruthy();
  });

  it("a desk with no instructions offers set up with the orchestrator", async () => {
    const t = await setup(payloadFor("setup"));
    await t.user.click(within(screen.getByRole("main", { name: "Desk home" })).getByRole("button", { name: "Set up with the orchestrator" }));
    expect(t.calls).toContainEqual({ method: "openSession", params: { id: "orch-2" } });
  });

  it("opens an item's session through the bridge", async () => {
    const t = await setup(deskPayload(), { link: "w1" });
    // the header's button (the phone's top bar has one too)
    await t.user.click((await main().findAllByRole("button", { name: "Open session" })).at(-1)!);
    expect(t.calls).toContainEqual({ method: "openSession", params: { id: "sess-w1" } });
  });

  it("Instructions: the text, History and Restore", async () => {
    const t = await setup(deskPayload());
    await t.user.click(screen.getByRole("button", { name: "Instructions" }));
    expect(sent(t.calls, "focus")).toContainEqual({ key: "instructions", version: null });
    await act(() => t.store.poll());
    const ins = within(screen.getByRole("main", { name: "Instructions" }));
    expect(await ins.findByText("At most three work sessions.")).toBeTruthy();
    await t.user.click(ins.getByRole("button", { name: "History" }));
    await t.user.click(ins.getByText("First draft"));
    expect(sent(t.calls, "focus").at(-1)).toEqual({ key: "instructions", version: 2 });
  });

  it("Pause sends desk.pause; folds send folds.set", async () => {
    const t = await setup(deskPayload());
    await t.user.click(screen.getByRole("button", { name: "Pause" }));
    expect(sent(t.calls, "desk.pause")).toEqual([{ paused: true }]);
    await t.user.click(within(screen.getByRole("region", { name: "Done" })).getByRole("button", { name: /Done/ }));
    expect(sent(t.calls, "folds.set")).toEqual([{ folded: { done: false } }]);
  });

  it("read-only: no focus action and buttons off", async () => {
    const t = await setup(deskPayload("w1"), { readOnly: true, link: "w1" });
    await main().findByText(/three steps/);
    expect(sent(t.calls, "focus")).toEqual([]);
    expect((main().getByRole("button", { name: "Approve plan" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("an added idea shows what you asked for", async () => {
    const t = await setup(deskPayload(), { link: "w8" });
    await act(() => t.store.poll());
    expect(within(await main().findByRole("region", { name: "What you asked for" })).getByText(/one in twenty fail/)).toBeTruthy();
    expect(main().getByText("No card now")).toBeTruthy();
  });

  it("a worker refusal shows under the buttons", async () => {
    const p = deskPayload();
    const t = await setup(p, { link: "w1" });
    await act(() => t.store.poll());
    await main().findByText(/three steps/);
    p.ctx = { ...p.ctx, rev: 7, msgs: { w1: "The card changed since you read it; read it again before you click." }, msgAt: { w1: 2 } };
    await act(() => t.store.poll());
    expect(main().getByText("The card changed since you read it; read it again before you click.")).toBeTruthy();
  });

  it("keyboard: arrows move through the list", async () => {
    const t = await setup(deskPayload());
    await main().findByText(FULL.w4.title!);
    await t.user.keyboard("{ArrowDown}");
    expect(await main().findByText(FULL.w1.title!)).toBeTruthy();
  });
});

/** A dashboard with two desks; desks.set turns desks on or off unless the setting decides. */
function twoDesks(o: { on?: string[]; from?: "setting" | "page" | null; pageId?: string; readOnly?: boolean } = {}) {
  const calls: Call[] = [];
  const bodies = { build: deskPayload(), review: reviewPayload() };
  let on = o.on ?? ["build", "review"];
  let from = o.from === undefined ? (on.length ? "page" : null) : o.from;
  let rev = 1;
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      calls.push({ method, params: p });
      if (method === "plugins.uiState") return uiBody(indexPayload(bodies, { on, from, rev }), bodies) as T;
      if (method === "action" && p?.method === "desks.set") {
        on = (p.params as { enabled: string[] }).enabled;
        from = "page";
        rev += 1;
      }
      if (method === "action" && p?.method === "focus") {
        const q = p.params as { key: string; desk: string };
        if (q.desk === "review") bodies.review.focus = structuredClone(REVIEW_FULL[q.key]) ?? null;
      }
      return null as T;
    },
    subscribe(l) {
      l("context", { readOnly: !!o.readOnly, cityhall: false, pluginId: PLUGIN, pageId: o.pageId ?? "desk", link: null });
      return () => {};
    },
  };
  render(<App store={createDeskStore(bridge, 60_000)} />);
  return { calls, user: userEvent.setup() };
}

const actionsOf = (calls: Call[], m: string) =>
  calls.filter((c) => c.method === "action" && c.params?.method === m).map((c) => c.params!.params as Record<string, unknown>);

describe("Desks", () => {
  it("the Desks Home lists what needs you across desks; a row opens its card in its desk", async () => {
    const t = twoDesks();
    const home = within(await screen.findByRole("main", { name: "Desks home" }));
    expect(await home.findByRole("heading", { name: "11 cards need you.", level: 2 })).toBeTruthy();
    const sw = within(screen.getByRole("navigation", { name: "Desks" }));
    expect(sw.getByRole("button", { name: "Home: 11 need you" }).getAttribute("aria-current")).toBe("page");
    expect(actionsOf(t.calls, "focus")).toEqual([]);
    await t.user.click(home.getByRole("button", { name: /^Review desk: widgets#19/ }));
    expect(await main().findByText(REVIEW_FULL[RM].title!)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Review desk", level: 1 })).toBeTruthy();
    expect(actionsOf(t.calls, "focus")).toContainEqual({ key: RM, desk: "review" });
    // the switcher back to the build desk: its own list
    await t.user.click(sw.getByRole("button", { name: /^Build desk/ }));
    expect(await screen.findByRole("heading", { name: "Build desk", level: 1 })).toBeTruthy();
    expect(await main().findByText(FULL.w4.title!)).toBeTruthy();
  });

  it("no desk on: the chooser; Turn on sends desks.set and lands on Home", async () => {
    const t = twoDesks({ on: [] });
    const ch = within(await screen.findByRole("main", { name: "Choose desks" }));
    expect(ch.getByRole("heading", { name: "Which desks do you want?" })).toBeTruthy();
    const go = ch.getByRole("button", { name: "Turn on" }) as HTMLButtonElement;
    expect(go.disabled).toBe(true);
    await t.user.click(ch.getByRole("checkbox", { name: /Review desk/ }));
    await t.user.click(go);
    expect(actionsOf(t.calls, "desks.set")).toEqual([{ enabled: ["review"] }]);
    expect(await screen.findByRole("main", { name: "Desks home" }, { timeout: 3000 })).toBeTruthy();
  });

  it("from the setting, or read-only: the chooser only shows", async () => {
    twoDesks({ on: [], from: "setting" });
    const ch = within(await screen.findByRole("main", { name: "Choose desks" }));
    expect(ch.getByText(/^Set in the plugin's Desks setting/)).toBeTruthy();
    expect(ch.getByRole("checkbox", { name: /Build desk/ }).matches(":disabled")).toBe(true);
    expect(ch.queryByRole("button", { name: "Turn on" })).toBeNull();
  });
});
