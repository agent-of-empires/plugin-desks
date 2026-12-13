// The Review desk on the shared page: the payloads come from the review worker itself
// (tests/review/page_fixture.py writes harness/review-desk.json), so these check the page on what
// the worker sends. Ported from the Review desk plugin's own page tests.
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import REVIEW_PAYLOADS from "../harness/review-desk.json" with { type: "json" };
import { indexPayload, PLUGIN, uiBody } from "../harness/fixtures";
import App from "./App";
import type { Bridge, Listener } from "./bridge";
import { entries, groupOf, linkOf, names, sameKey, tickedButton } from "./model";
import { createDeskStore } from "./store";
import type { CardAction, Item, Payload } from "./types";

type Call = { method: string; params?: Record<string, unknown> };
const R = "acme/widgets";
const ALL = REVIEW_PAYLOADS as unknown as Record<string, Payload>;
const payload = (focus = ""): Payload => structuredClone(ALL[focus] ?? ALL[""]);
const full = (key: string) => payload(key).focus as Item;

function fakeBridge(p: Payload, ctx: Record<string, unknown> = {}) {
  const calls: Call[] = [];
  let listener: Listener | null = null;
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const q = params as Record<string, unknown> | undefined;
      calls.push({ method, params: q });
      if (method === "plugins.uiState") return uiBody(indexPayload({ review: p }, { on: ["review"] }), { review: p }) as T;
      if (method === "action" && q?.method === "focus") {
        const key = (q.params as { key: string }).key;
        p.focus = ALL[key]?.focus ? structuredClone(ALL[key].focus!) : null;
        p.ctx = { ...p.ctx, rev: (p.ctx?.rev || 0) + 1 };
      }
      return null as T;
    },
    subscribe(l) {
      listener = l;
      l("context", { readOnly: false, cityhall: false, pluginId: PLUGIN, pageId: "review", link: null, ...ctx });
      return () => {
        listener = null;
      };
    },
  };
  return { bridge, calls, push: (e: string, d: unknown) => listener?.(e, d) };
}

const main = () => within(screen.getByRole("main", { name: "Card" }));
const list = () => within(screen.getByRole("navigation", { name: "Cards" }));
const sent = (calls: Call[], m: string) =>
  calls
    .filter((c) => c.method === "action" && c.params?.method === m)
    .map((c) => {
      const { desk, ...rest } = c.params!.params as Record<string, unknown>;
      expect(desk).toBe("review");
      return rest;
    });

const setup = async (p: Payload = payload(), ctx?: Record<string, unknown>) => {
  const f = fakeBridge(p, ctx);
  const store = createDeskStore(f.bridge, 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Review desk", level: 1 });
  return { ...f, store, user: userEvent.setup() };
};

/** Open the card for key and wait for it in full. */
const open = async (t: Awaited<ReturnType<typeof setup>>, key: string) => {
  await t.user.click(list().getByRole("button", { name: new RegExp(full(key).title!.replace(/[-[\]{}()*+?.,\\^$|#]/g, "\\$&")) }));
  await act(() => t.store.poll());
};

describe("the Review desk's cards on the shared page", () => {
  it("shows the first card that needs you and asks the worker to focus it", async () => {
    const t = await setup();
    expect(await main().findByText("Add a --dry-run flag")).toBeTruthy();
    expect(sent(t.calls, "focus")).toContainEqual({ key: `${R}#17` });
  });

  it("opens on the deep-linked card: its key with / and # as ~", async () => {
    const t = await setup(payload(), { link: "acme~widgets~18" });
    await act(() => t.store.poll());
    expect(await main().findByText("Rework the session list")).toBeTruthy();
  });

  it("the review, its inline comments and the stack it sits in, verbatim", async () => {
    const t = await setup();
    await act(() => t.store.poll());
    const review = within(await main().findByRole("region", { name: "Review" }));
    expect(review.getByText(/The flag is read once/)).toBeTruthy();
    const inline = within(main().getByRole("region", { name: "Inline comments" }));
    expect(inline.getByText("src/cli.rs:42")).toBeTruthy();
    expect(inline.getByText("unwrap")).toBeTruthy();
    expect(main().getByText("Stacked on")).toBeTruthy();
    expect(main().getByText("Base").parentElement!.textContent).toContain("main");
  });

  it("Approve carries the ticked stale reviews, named in its label", async () => {
    const t = await setup();
    await act(() => t.store.poll());
    expect(await main().findByRole("button", { name: "Approve and dismiss bob's review" })).toBeTruthy();
    expect(main().getByRole("button", { name: "Dismiss bob's review" })).toBeTruthy();
    await t.user.click(main().getByRole("checkbox", { name: /Dismiss bob's stale review/ }));
    // dismissing alone needs one ticked
    expect((main().getByRole("button", { name: "Tick a review to dismiss" }) as HTMLButtonElement).disabled).toBe(true);
    await t.user.click(main().getByRole("button", { name: "Approve" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `${R}#17`, action: "approve", ticks: [] });
  });

  it("only the draft's verdict decides; the others rewrite through the reviewer, no note needed", async () => {
    const t = await setup();
    await open(t, `${R}#18`);
    expect(main().queryByRole("button", { name: "Approve" })).toBeNull();
    expect(main().getByRole("button", { name: "Request changes" })).toBeTruthy();
    await t.user.click(main().getByRole("button", { name: "Rewrite as approval" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `${R}#18`, action: "send_back", variant: "approve" });
  });

  it("a typed note makes Send back the filled button and goes with the click", async () => {
    const t = await setup();
    await act(() => t.store.poll());
    await t.user.click(await main().findByRole("button", { name: "Add a note" }));
    await t.user.type(main().getByRole("textbox", { name: /Note on/ }), "Tests?");
    const back = main().getByRole("button", { name: "Send back with note" });
    expect(back.getAttribute("data-primary")).toBe("true");
    expect((main().getByRole("button", { name: "Approve and dismiss bob's review" }) as HTMLButtonElement).disabled).toBe(false);
    await t.user.click(back);
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `${R}#17`, action: "send_back", reason: "Tests?" });
  });

  it("fork CI: the ticked PRs, counted in the label; none ticked, nothing to click", async () => {
    const t = await setup();
    await open(t, `${R}#ci`);
    const ci = main();
    expect(ci.getByText(/touches \.github\/workflows/)).toBeTruthy();
    expect(ci.getByRole("button", { name: "Approve CI runs for 1 PR" })).toBeTruthy();
    await t.user.click(ci.getByRole("checkbox", { name: /#21 Fix a typo/ }));
    expect((ci.getByRole("button", { name: "Tick a pull request first" }) as HTMLButtonElement).disabled).toBe(true);
    await t.user.click(ci.getByRole("checkbox", { name: /#21 Fix a typo/ }));
    await t.user.click(ci.getByRole("checkbox", { name: /#22 Touch the workflow/ }));
    await t.user.click(ci.getByRole("button", { name: "Approve CI runs for 2 PRs" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `${R}#ci`, action: "ci_approve", ticks: ["21", "22"] });
  });

  it("an admin merge shows its reason and what it bypasses, and acts only with its switch on", async () => {
    const t = await setup();
    await open(t, `${R}#m19`);
    expect(main().getByRole("region", { name: "Why an admin merge" }).textContent).toContain("stuck on a runner");
    const admin = main().getByRole("button", { name: "Admin merge" }) as HTMLButtonElement;
    expect(admin.disabled).toBe(true);
    await t.user.click(main().getByRole("switch"));
    await t.user.click(admin);
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ action: "merge_admin", switches: { merge_admin: true } });
  });

  it("a card the orchestrator wrote no note for says so", async () => {
    const t = await setup();
    await open(t, `${R}#i23`);
    expect(main().getByText("No note yet")).toBeTruthy();
    expect(main().getByRole("region", { name: "Reply" }).textContent).toContain("a fix is in #17");
  });

  it("a queued decision shows Queued with Undo", async () => {
    const t = await setup();
    await open(t, `${R}#25`);
    expect(main().getAllByText(/Queued/).length).toBeGreaterThan(0);
    await t.user.click(main().getByRole("button", { name: "Undo" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `${R}#25`, action: "undo" });
  });

  it("rows: the desk's chip, CI by name, the author unless it is you", async () => {
    await setup();
    const need = within(screen.getByRole("region", { name: "Needs you" }));
    const chips = need.getAllByRole("button").map((b) => b.querySelector("[data-chip]")?.textContent).filter(Boolean);
    expect(chips).toEqual(["PR", "PR", "Merge", "CI", "Issue", "Stale"]);
    const ci = need.getByRole("button", { name: /Fork CI waiting for approval/ });
    expect(ci.querySelector("[data-ref]")!.textContent).toBe("CI");
    expect(need.getByRole("button", { name: /Add a --dry-run flag/ }).querySelector("[data-author]")!.textContent).toBe("grace");
  });

  it("In progress: a review at work with no card yet, and a card with the reviewer", async () => {
    const t = await setup();
    const wait = within(screen.getByRole("region", { name: "In progress" }));
    const run = wait.getByRole("button", { name: /Add a theme/ });
    expect(run.querySelector("[data-chip]")!.textContent).toBe("at work");
    expect(wait.getByRole("button", { name: /Tidy the docs/ }).querySelector("[data-chip]")!.textContent).toBe("with reviewer");
    await t.user.click(run);
    expect(main().getByText(/No card yet/)).toBeTruthy();
    await t.user.click(main().getAllByRole("button", { name: "Open session" })[0]);
    expect(t.calls.some((c) => c.method === "sessions.open" || JSON.stringify(c.params || {}).includes("sess-29"))).toBe(true);
  });

  it("Done lists what the orchestrator did not look at, and Bring back asks it to", async () => {
    const t = await setup();
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const done = within(screen.getByRole("region", { name: "Done" }));
    expect(done.getByRole("button", { name: /Old work/ }).querySelector("[data-row-note]")!.textContent).toBe("Approved at 6666666.");
    await t.user.click(done.getByRole("button", { name: /Pull request not looked at/ }));
    expect(main().getByText("a bot's PR")).toBeTruthy();
    await t.user.click(main().getByRole("button", { name: "Bring back" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `skip:${R}:pr:30`, action: "bring_back" });
  });

  it("a set aside card says why on its row and offers Bring back", async () => {
    const t = await setup();
    await t.user.click(screen.getByRole("button", { name: /^Done/ }));
    const row = within(screen.getByRole("region", { name: "Done" })).getByRole("button", { name: /Bump a dep/ });
    expect(row.querySelector("[data-row-note]")!.textContent).toBe("left to its reviewers");
    await open(t, `${R}#27`);
    expect(main().getAllByText("Set aside").length).toBeGreaterThan(0);
    await t.user.click(main().getByRole("button", { name: "Bring back" }));
    expect(sent(t.calls, "decide").at(-1)).toMatchObject({ key: `${R}#27`, action: "bring_back" });
  });

  it("read-only: no focus asked, and no decision can be made", async () => {
    const t = await setup(payload(`${R}#17`), { readOnly: true });
    await act(() => t.store.poll());
    expect(sent(t.calls, "focus")).toEqual([]);
    const buttons = main().getAllByRole("button").filter((b) => b.getAttribute("data-action"));
    expect(buttons.length).toBeGreaterThan(0);
    expect(buttons.every((b) => (b as HTMLButtonElement).disabled)).toBe(true);
  });
});

describe("the page model on review payloads", () => {
  it("a key with / and # links with ~ and matches either way", () => {
    expect(linkOf(`${R}#m19`)).toBe("acme~widgets~m19");
    expect(linkOf("w12")).toBe("w12");
    expect(sameKey(`${R}#17`, "acme~widgets~17") && sameKey(`${R}#17`, `${R}#17`)).toBe(true);
  });

  it("the worker's group wins over the state", () => {
    const p = payload();
    const g = (k: string) => groupOf(p.items!.find((x) => x.key === k)!);
    expect([g(`${R}#25`), g(`${R}#27`), g(`${R}#26`)]).toEqual(["wait", "done", "done"]);
  });

  it("every row in order: a review at work in In progress, skips last in Done", () => {
    const keys = entries(payload()).map((e) => `${e.group}:${e.key}`);
    expect(keys.filter((k) => k.startsWith("wait:"))[0]).toBe("wait:run:sess-29");
    expect(keys.slice(-2)).toEqual([`done:skip:${R}:pr:30`, `done:skip:${R}:issue:31`]);
  });

  it("a ticked label names, counts and hides", () => {
    const it = full(`${R}#ci`);
    const b = it.card!.actions!.find((a) => a.action === "ci_approve") as CardAction;
    expect(tickedButton(it, b, {}).label).toBe("Approve CI runs for 1 PR");
    expect(tickedButton(it, b, { [it.key]: [] })).toEqual({ label: "Tick a pull request first", show: true, ok: false });
    expect(tickedButton(it, { ...b, ticked: { hide: true } }, { [it.key]: [] }).show).toBe(false);
    expect(names(["a", "b", "c"])).toBe("a, b and c");
  });
});
