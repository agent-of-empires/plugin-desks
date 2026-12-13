import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { deskPayload, emptyPayload, FULL, K, L, MEDIA, payloadFor } from "../harness/fixtures";
import { clock } from "./model";
import App from "./App";
import type { Bridge, Listener } from "./bridge";
import { createDeskStore } from "./store";
import type { Payload } from "./types";

const saved = { text: "" };

/** A dashboard stand-in: answers plugins.uiState and action, records what the page sends. */
function fakeBridge(payload: Payload, ctx: Record<string, unknown> = {}) {
  saved.text = "Watch acme/widgets only.";
  const calls: { method: string; params?: Record<string, unknown> }[] = [];
  let listener: Listener | null = null;
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      calls.push({ method, params: p });
      if (method === "plugins.uiState") return { entries: [{ plugin_id: "dev.njbrake.review-desk", slot: "page", id: "desk", payload }] } as T;
      if (method === "action" && p?.method === "focus") {
        const key = (p.params as { key: string }).key;
        payload.focus = FULL[key] || null;
        if (key === "instructions")
          payload.instructions = {
            text: saved.text,
            custom: true,
            history: [{ id: 3, at: "2026-12-10T13:00:00Z", by: "orchestrator", kind: "orchestrator", why: "Only widgets, as asked" }],
          };
        payload.ctx = { ...payload.ctx, rev: (payload.ctx?.rev || 0) + 1 };
      }
      return null as T;
    },
    subscribe(l) {
      listener = l;
      l("context", { readOnly: false, cityhall: false, pluginId: "dev.njbrake.review-desk", link: null, ...ctx });
      return () => {
        listener = null;
      };
    },
  };
  return { bridge, calls, push: (e: string, d: unknown) => listener?.(e, d) };
}

/** The card pane: card titles and notes also show in the list. */
const main = () => within(screen.getByRole("main", { name: "Card" }));

const setup = (payload: Payload, ctx?: Record<string, unknown>) => {
  const f = fakeBridge(payload, ctx);
  const store = createDeskStore(f.bridge, 60_000);
  render(<App store={store} />);
  return { ...f, store };
};

describe("App", () => {
  it("shows the first card and asks the worker to focus it", async () => {
    const { calls, store } = setup(deskPayload());
    expect(await main().findByText("Add --dry-run to aoe plugin update")).toBeTruthy();
    expect(calls).toContainEqual({ method: "action", params: { method: "focus", params: { key: K("17") } } });
    await act(() => store.poll());
    // the draft opens by default; findings come from the review with their levels
    expect(await main().findByText("Drafted review")).toBeTruthy();
    expect(main().getByText("2 inline")).toBeTruthy();
    // the orchestrator's body, and the code-made CI chip in the header
    expect(main().getByText(/two small nits, neither blocks/)).toBeTruthy();
    expect(main().queryByText("CI green")).toBeNull(); // checks are the orchestrator's to write, not a chip
    expect(main().queryByText("P3 2")).toBeNull();
    expect(main().queryByRole("region", { name: "Findings" })).toBeNull(); // the review's notes are not the card's text
    const draft = main().getByText("Drafted review").closest("details")!;
    expect(draft.open).toBe(true);
    await userEvent.setup().click(main().getByText("Drafted review"));
    expect(draft.open).toBe(false);
  });

  it("opens on the deep-linked card", async () => {
    setup(deskPayload(), { link: L("m40") });
    expect(await screen.findByRole("article", { name: "Merge #40" })).toBeTruthy();
    expect(screen.getByRole("button", { current: true }).textContent).toContain("Bump ratatui to 0.30");
  });

  it("a typed note leaves the decide buttons on; Send back sends it and clears it", async () => {
    const user = userEvent.setup();
    const { calls, store } = setup(deskPayload(), { link: L("i52") });
    await main().findByText(/Sessions vanish/);
    await act(() => store.poll());
    const post = screen.getByRole("button", { name: "Post reply" }) as HTMLButtonElement;
    expect(post.disabled).toBe(false);
    // on a desktop the note box is open under the header's buttons
    const box = screen.getByRole("textbox", { name: "Note to the reviewer on #52" });
    await user.type(box, "Ask for logs too.");
    expect(post.disabled).toBe(false);
    await user.click(screen.getByRole("button", { name: "Send back with note" }));
    await waitFor(() =>
      expect(calls).toContainEqual({ method: "action", params: { method: "decide", params: expect.objectContaining({ key: K("i52"), action: "send_back", reason: "Ask for logs too." }) } }),
    );
    expect(calls.some((c) => (c.params as { params?: { action?: string } } | undefined)?.params?.action === "issue_reply")).toBe(false);
    expect((box as HTMLTextAreaElement).value).toBe("");
  });

  it("a decision takes the note along to the orchestrator", async () => {
    const user = userEvent.setup();
    const { calls, store } = setup(deskPayload(), { link: L("i52") });
    await main().findByText(/Sessions vanish/);
    await act(() => store.poll());
    await user.type(screen.getByRole("textbox", { name: "Note to the reviewer on #52" }), "Ask for the macOS version.");
    await user.click(screen.getByRole("button", { name: "Post reply" }));
    await waitFor(() =>
      expect(calls).toContainEqual({
        method: "action",
        params: { method: "decide", params: expect.objectContaining({ key: K("i52"), action: "issue_reply", reason: "Ask for the macOS version." }) },
      }),
    );
  });

  it("a queued decision shows Queued and offers Undo; a working one does not", async () => {
    const user = userEvent.setup();
    const k = K("i52");
    const was = FULL[k];
    const dec = { action: "issue_reply", at: "2026-12-10T13:40:00Z" };
    FULL[k] = { ...was, state: "decided", decision: dec };
    try {
      const p = deskPayload();
      p.cards = p.cards!.map((c) => (c.key === k ? { ...c, state: "decided", decision: dec } : c));
      const { calls, store } = setup(p, { link: L("i52") });
      await main().findByText(/Sessions vanish/);
      await act(() => store.poll());
      expect(main().getAllByText(/Queued: Post reply\./).length).toBeGreaterThan(0);
      await user.click(main().getByRole("button", { name: "Undo" }));
      await waitFor(() =>
        expect(calls).toContainEqual({ method: "action", params: { method: "decide", params: expect.objectContaining({ key: k, action: "undo" }) } }),
      );
    } finally {
      FULL[k] = was;
    }
  });

  it("only the draft's verdict decides; the others rewrite through the reviewer", async () => {
    const user = userEvent.setup();
    const { calls, store } = setup(deskPayload());
    await main().findByText(/dry-run to aoe/);
    await act(() => store.poll());
    expect(screen.queryByRole("button", { name: "Request changes" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Rewrite as change request" }));
    await waitFor(() =>
      expect(calls).toContainEqual({ method: "action", params: { method: "decide", params: expect.objectContaining({ key: K("17"), action: "send_back", rewrite: "request_changes" }) } }),
    );
  });

  it("read-only: no focus action, buttons off, and no warning about it", async () => {
    const { calls } = setup(deskPayload(), { readOnly: true });
    await main().findByText("Add --dry-run to aoe plugin update");
    expect(screen.queryByText(/decisions are off/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Warnings" })).toBeNull();
    expect(calls.some((c) => c.method === "action")).toBe(false);
    expect((screen.getByRole("button", { name: /^Approve/ }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("a used-up GitHub quota and a failed repo are banner lines, worst first, each with its detail", async () => {
    setup(payloadFor("github-quota"));
    const banner = await screen.findByRole("region", { name: "Warnings" });
    const lines = within(banner).getAllByRole("listitem");
    expect(lines.map((l) => l.getAttribute("data-warning"))).toEqual(["read", "quota"]);
    expect(lines[0].textContent).toContain("GitHub read failed for grace/gizmo: Not Found (HTTP 404)");
    expect(lines[0].textContent).toContain("request id 3333:4444");
    expect(lines[1].textContent).toContain(`GitHub quota used up, next read at ${clock("2026-12-10T15:42:00Z")}`);
    expect(lines[1].querySelector("[role=alert]")).toBeNull(); // quiet: not an alert
    expect(lines[1].textContent).toContain("request id 0000:1111:2222");
    expect(within(banner).queryByRole("button", { name: /^Dismiss/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /notices?/ })).toBeNull();
  });

  it("a card shows the review's pick in its order, each with its caption and who posted it", async () => {
    setup({ ...payloadFor("closed"), media: MEDIA[K("50")] }, { link: L("50") });
    const box = await screen.findByRole("region", { name: "Images and videos" });
    const items = box.querySelectorAll("[data-media-item]");
    expect([...items].map((x) => x.querySelector("[data-media-caption]")?.textContent)).toEqual([
      "Before: the old rows, dark theme",
      "Demo: collapsing and expanding a group",
      "The whole sidebar at 1440px",
      "After: compact rows, dark theme",
    ]);
    expect(items[0].textContent).toContain("@frank in the description");
    expect(within(box).getByRole("button", { name: "Before: the old rows, dark theme: view full size" })).toBeTruthy();
    expect(within(box).getByRole("img", { name: "A frame of Demo: collapsing and expanding a group" })).toBeTruthy();
    expect(items[1].textContent).toContain("videos can't play inside aoe");
    expect(items[2].textContent).toContain("@grace in a review comment");
    expect(items[3].textContent).toContain("@frank in a comment");
  });

  it("a card with no pick shows no media block", async () => {
    setup({ ...payloadFor("closed"), media: null }, { link: L("50") });
    await screen.findByRole("main");
    expect(screen.queryByRole("region", { name: "Images and videos" })).toBeNull();
  });

  it("a disk under the floor is an alert line in the banner that says no review starts", async () => {
    const p = deskPayload();
    p.status = { ...p.status, disk: { freeGB: 12, floorGB: 40, low: true } };
    setup(p);
    const banner = await screen.findByRole("region", { name: "Warnings" });
    const line = within(banner).getByRole("alert");
    expect(line.textContent).toContain("Disk low: 12 GB free, no new reviews");
    expect(line.textContent).toContain("under 40 GB free");
  });

  it("a disk with room shows no warning, and no banner at all", async () => {
    const p = deskPayload();
    p.status = { ...p.status, disk: { freeGB: 300, floorGB: 40, low: false } };
    setup(p);
    await screen.findByRole("main");
    expect(screen.queryByText(/Disk low/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Warnings" })).toBeNull();
  });

  it("a stopped orchestrator leads the banner with its Retry", async () => {
    const user = userEvent.setup();
    const p = deskPayload();
    p.orch = { ...p.orch!, status: "blocked", failure: { code: "create_failed", reason: "unknown tool", hint: "" } };
    p.status = { ...p.status, disk: { freeGB: 12, floorGB: 40, low: true } };
    const { calls } = setup(p);
    const banner = await screen.findByRole("region", { name: "Warnings" });
    const lines = within(banner).getAllByRole("listitem");
    expect(lines.map((l) => l.getAttribute("data-warning"))).toEqual(["stopped", "disk"]);
    expect(lines[0].textContent).toContain("Orchestrator stopped: create_failed");
    await user.click(within(lines[0]).getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(calls.some((c) => JSON.stringify(c).includes("retry"))).toBe(true));
  });

  it("old Done cards left out to fit the page: a quiet line under Done, no warning", async () => {
    const user = userEvent.setup();
    setup({ ...deskPayload(), omitted: 3 });
    await user.click(await screen.findByRole("button", { name: /^Done and set aside/ }));
    expect((await screen.findByText(/^showing the latest \d+$/)).getAttribute("data-omitted")).not.toBeNull();
    expect(screen.queryByText(/left out/)).toBeNull();
    expect(screen.queryByRole("region", { name: "Warnings" })).toBeNull();
  });

  it("an empty desk opens on the home, calm", async () => {
    setup(emptyPayload());
    const home = await screen.findByRole("main", { name: "Desk home" });
    expect(within(home).getByRole("heading", { name: "Nothing needs you." })).toBeTruthy();
    expect(within(home).getByText("No reviews running and no cards waiting.")).toBeTruthy();
  });

  it("a desk with no instructions offers to set it up with the orchestrator", async () => {
    const user = userEvent.setup();
    const { calls } = setup(payloadFor("setup"));
    const home = await screen.findByRole("main", { name: "Desk home" });
    const panel = within(home).getByRole("region", { name: "Set up the desk" });
    expect(panel.textContent).toContain("Nothing is watched or reviewed until you agree");
    await user.click(within(panel).getByRole("button", { name: "Set up with the orchestrator" }));
    expect(calls).toContainEqual({ method: "openSession", params: { id: "orch-2" } });
  });

  it("the Home row opens the home; a card there opens the card", async () => {
    const user = userEvent.setup();
    setup(deskPayload());
    await main().findByText("Add --dry-run to aoe plugin update"); // something needs you: the first card
    await user.click(screen.getByRole("button", { name: /^Home/ }));
    const home = await screen.findByRole("main", { name: "Desk home" });
    expect(within(home).getByRole("heading", { name: "7 cards need you." })).toBeTruthy();
    await user.click(within(home).getByRole("button", { name: /^#35 Retry plugin installs/ }));
    expect(await main().findByText("New commits since the draft")).toBeTruthy();
  });

  it("opens the review session through the bridge", async () => {
    const user = userEvent.setup();
    const { calls } = setup(deskPayload(), { link: L("i52") });
    await main().findByText(/Sessions vanish/);
    await user.click(screen.getAllByRole("button", { name: "Open review session" })[0]);
    expect(calls).toContainEqual({ method: "openSession", params: { id: "sess-i52" } });
  });

  it("shows the orchestrator's state and note, not its summary", async () => {
    const user = userEvent.setup();
    setup(deskPayload(null, 1, "unavailable"));
    expect((await screen.findAllByText(/Only you can unblock it/)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/^Six need you;/)).toBeNull();
    const chip = screen.getByRole("button", { name: "Desk status: Orchestrator unavailable, retrying. Details" });
    expect(chip.getAttribute("title")).toMatch(/Session \d+.*GitHub read/);
    await user.click(chip);
    expect(within(screen.getByRole("dialog", { name: "Desk status" })).getByText(/Session \d+, started/)).toBeTruthy();
    await user.keyboard("{Escape}");
    const banner = screen.getByRole("region", { name: "Warnings" });
    expect(within(banner).getByRole("alert").textContent).toContain("Orchestrator unavailable · retrying");
    expect(within(banner).getByRole("alert").textContent).toContain("Could not reach the orchestrator");
    expect((await screen.findAllByText(/Only you can unblock it/)).length).toBeGreaterThan(0);
  });

  it("a row names whose item it is, but not on the maintainer's own", async () => {
    setup(deskPayload());
    const list = await screen.findByRole("navigation", { name: "Cards" });
    const row = (n: string) => list.querySelector(`button[data-key="${K(n)}"]`)!;
    await waitFor(() => expect(row("17")).toBeTruthy());
    expect(row("17").querySelector("[data-author]")?.textContent).toBe("grace");
    expect(row("m46").querySelector("[data-author]")?.textContent).toBe("carol");
    // dave is the maintainer: his merge card names no one
    expect(row("m40").querySelector("[data-author]")).toBeNull();
    expect(row("m40").textContent).not.toContain("dave");
    // plain text, no @
    expect(list.textContent).not.toContain("@grace");
  });

  it("a row with a note puts the author first: login · note", async () => {
    const user = userEvent.setup();
    setup(deskPayload());
    await user.click(await screen.findByRole("button", { name: /^Done and set aside/ }));
    // #9 is done: its row's note is its result
    const row = await waitFor(() => document.querySelector(`button[data-key="${K("9")}"]`)!);
    const line = row.querySelector("[data-author]")!.parentElement!;
    expect(line.textContent).toMatch(/^erin · \S/);
  });

  it("Bring back sends a decide from Done and set aside", async () => {
    const user = userEvent.setup();
    const { calls } = setup(deskPayload());
    await user.click(await screen.findByRole("button", { name: /^Done and set aside/ }));
    await user.click(screen.getByText(/· Fits; no P2\+; bob is reviewing it\.$/, { selector: "span" }));
    await user.click(await screen.findByRole("button", { name: "Bring back" }));
    await waitFor(() =>
      expect(calls).toContainEqual({ method: "action", params: { method: "decide", params: expect.objectContaining({ key: K("48"), action: "bring_back", reason: "" }) } }),
    );
  });

  it("shows the instructions read-only, who changed them last, and one button to the orchestrator", async () => {
    const user = userEvent.setup();
    const { calls, store } = setup(deskPayload(), { link: "instructions" });
    const view = await screen.findByRole("main", { name: "Instructions" });
    expect(calls).toContainEqual({ method: "action", params: { method: "focus", params: { key: "instructions", version: null } } });
    await act(() => store.poll());
    const doc = await within(view).findByRole("article", { name: "Desk instructions" });
    await waitFor(() => expect(doc.textContent).toContain("Watch acme/widgets only."));
    expect(within(view).queryByRole("textbox")).toBeNull();
    expect(within(view).getByText(/^Changed .* by the orchestrator: Only widgets, as asked\.$/)).toBeTruthy();
    for (const gone of ["Save", "Upload .txt or .md", "Reset to defaults"]) expect(within(view).queryByRole("button", { name: gone })).toBeNull();
    await user.click(within(view).getByRole("button", { name: "Change with the orchestrator" }));
    expect(calls.some((c) => c.method === "openSession")).toBe(true);
  });

  it("the top bar toggles between the cards and the instructions", async () => {
    const user = userEvent.setup();
    setup(deskPayload());
    await main().findByText("Add --dry-run to aoe plugin update");
    await user.click(screen.getByRole("button", { name: "Instructions" }));
    expect(await screen.findByRole("main", { name: "Instructions" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Instructions" }));
    expect(await screen.findByRole("main", { name: "Card" })).toBeTruthy();
  });

  it("Pause and Resume send desk.pause; paused shows with when", async () => {
    const user = userEvent.setup();
    const { calls } = setup(deskPayload());
    await main().findByText("Add --dry-run to aoe plugin update");
    await user.click(screen.getByRole("button", { name: "Pause" }));
    expect(calls).toContainEqual({ method: "action", params: { method: "desk.pause", params: { paused: true } } });
    const p = deskPayload();
    setup({ ...p, ctx: { ...p.ctx, paused: "2026-12-10T14:05:00Z" } });
    expect((await screen.findAllByRole("button", { name: /^Desk status: Paused, since \d/ })).length).toBeGreaterThan(0);
    expect(screen.queryByRole("region", { name: "Warnings" })).toBeNull(); // paused is the status, not a warning
    expect(screen.getAllByRole("button", { name: "Resume" }).length).toBeGreaterThan(0);
  });
});
