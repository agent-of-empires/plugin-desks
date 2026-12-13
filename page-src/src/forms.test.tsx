import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { deskPayload, FORM_ORDER, FULL, PLUGIN, uiBody } from "../harness/fixtures";
import App from "./App";
import type { Bridge } from "./bridge";
import { answersOf, choose, groupOf, homeOf, unanswered } from "./model";
import { createDeskStore } from "./store";
import type { FormAnswer, Payload } from "./types";

type Call = { method: string; params?: Record<string, unknown> };

function fakeBridge(payload: Payload) {
  const calls: Call[] = [];
  const bridge: Bridge = {
    ready: Promise.resolve(),
    async call<T>(method: string, params?: object): Promise<T> {
      const p = params as Record<string, unknown> | undefined;
      calls.push({ method, params: p });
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
  return { bridge, calls };
}

const decided = (calls: Call[]) =>
  calls.filter((c) => c.method === "action" && c.params?.method === "decide").map((c) => c.params!.params as Record<string, unknown>);

async function openCard(key: string) {
  const f = fakeBridge(deskPayload(null, 1, "idle", FORM_ORDER));
  const store = createDeskStore(f.bridge, 60_000);
  render(<App store={store} />);
  await screen.findByRole("heading", { name: "Build desk", level: 1 });
  const user = userEvent.setup();
  const row = (await screen.findAllByRole("button")).find((b) => b.getAttribute("data-key") === key)!;
  await user.click(row);
  const main = within(screen.getByRole("main", { name: "Card" }));
  await main.findByText(FULL[key].title!);
  return { ...f, user, main };
}

describe("the question form", () => {
  it("shows each question with its header, the recommended option first, and Other", async () => {
    const { main } = await openCard("w13");
    const qs = await main.findAllByRole("group");
    const form = qs.filter((g) => g.tagName === "FIELDSET");
    expect(form.map((g) => g.querySelector("[data-header]")!.textContent)).toEqual(["Push", "Who", "Checks"]);
    const push = within(form[0]);
    expect(push.getAllByRole("radio").length).toBe(3); // two options and Other
    expect(form[0].querySelector("[data-rec]")!.textContent).toContain("Recommended");
    expect(within(form[2]).getAllByRole("checkbox").length).toBe(4);
    expect(push.getByRole("textbox", { name: "Push: your own answer" })).toBeTruthy();
  });

  it("keeps Submit off until every question has an answer, then sends them all with the note", async () => {
    const { main, user, calls } = await openCard("w13");
    const submit = await main.findByRole("button", { name: "Submit" });
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    expect(main.getByText(/Push, Who, Checks left/)).toBeTruthy();
    await user.click(main.getByRole("radio", { name: /Push now/ }));
    await user.click(main.getByRole("radio", { name: /^You/ }));
    expect((submit as HTMLButtonElement).disabled).toBe(true);
    await user.click(main.getByRole("checkbox", { name: /e2e/ }));
    await user.click(main.getByRole("checkbox", { name: /lint/ }));
    await user.type(main.getByRole("textbox", { name: "Checks: your own answer" }), "the arm64 job");
    expect((submit as HTMLButtonElement).disabled).toBe(false);
    await user.click(main.getByRole("button", { name: /Add a note/ }));
    await user.type(main.getByRole("textbox", { name: /Note on/ }), "Rebase first.");
    await user.click(submit);
    await waitFor(() => expect(decided(calls).length).toBe(1));
    const [d] = decided(calls);
    expect(d).toMatchObject({
      key: "w13",
      action: "submit",
      reason: "Rebase first.",
      answers: { q1: { picks: ["Push now"] }, q2: { picks: ["You"] }, q3: { picks: ["lint", "e2e"], other: "the arm64 job" } },
    });
  });

  it("an Other answer replaces the pick of a one-answer question", async () => {
    const { main, user, calls } = await openCard("w13");
    await user.click(await main.findByRole("radio", { name: /Push now/ }));
    await user.type(main.getByRole("textbox", { name: "Push: your own answer" }), "after the demo");
    expect((main.getByRole("radio", { name: /Push now/ }) as HTMLInputElement).checked).toBe(false);
    const q1 = within(main.getAllByRole("group").find((g) => g.getAttribute("data-question") === "q1")!);
    expect((q1.getByRole("radio", { name: "Other" }) as HTMLInputElement).checked).toBe(true);
    await user.click(main.getByRole("radio", { name: /^The session/ }));
    await user.click(main.getByRole("checkbox", { name: /unit/ }));
    await user.click(main.getByRole("button", { name: "Submit" }));
    await waitFor(() => expect(decided(calls).length).toBe(1));
    expect(decided(calls)[0].answers).toEqual({
      q1: { picks: [], other: "after the demo" },
      q2: { picks: ["The session"] },
      q3: { picks: ["unit"] },
    });
  });
});

describe("tasks and updates", () => {
  it("lists tasks under Your tasks, apart from Needs you", async () => {
    await openCard("w14");
    const tasks = within(screen.getByRole("region", { name: "Your tasks" }));
    expect(tasks.getAllByRole("button").some((b) => b.getAttribute("data-key") === "w14")).toBe(true);
    const need = within(screen.getByRole("region", { name: "Needs you" }));
    expect(need.getAllByRole("button").some((b) => b.getAttribute("data-key") === "w14")).toBe(false);
  });

  it("shows the steps with a copy button per command, and Done and Can't do it", async () => {
    const { main, user, calls } = await openCard("w14");
    const steps = await main.findByRole("region", { name: "Steps" });
    expect([...steps.querySelectorAll("[data-command] pre")].map((x) => x.textContent)).toEqual(["grok login", "grok whoami"]);
    expect(within(steps).getByRole("button", { name: "Copy grok login" })).toBeTruthy();
    await user.click(main.getByRole("button", { name: "Can't do it" }));
    await waitFor(() => expect(decided(calls).length).toBe(1));
    expect(decided(calls)[0]).toMatchObject({ key: "w14", action: "cant" });
  });

  it("shows the item's updates newest first", async () => {
    const { main } = await openCard("w9");
    const ups = await main.findByRole("region", { name: /Updates/ });
    const lines = [...ups.querySelectorAll("[data-update] span")].map((x) => x.textContent);
    expect(lines[0]).toMatch(/CI is green/);
    expect(lines[2]).toMatch(/Started step 1/);
  });
});

describe("the form's model", () => {
  const none: FormAnswer = { picks: [], other: "" };
  it("one answer for a single question, any for a multi one", () => {
    expect(choose(choose(none, false, "a", true), false, "b", true).picks).toEqual(["b"]);
    expect(choose({ ...none, picks: ["a"] }, false, null, true)).toEqual({ picks: [], other: "", otherOn: true });
    expect(choose(choose(none, true, "a", true), true, "b", true).picks).toEqual(["a", "b"]);
    expect(choose({ picks: ["a"], other: "x", otherOn: false }, true, null, true)).toEqual({ picks: ["a"], other: "x", otherOn: true });
  });

  it("an Other with no words is no answer, and answers keep the card's order", () => {
    const it = structuredClone(FULL.w13);
    const forms = { w13: { q1: { picks: [], other: " ", otherOn: true }, q3: { picks: ["e2e", "lint"], other: "" } } };
    expect(unanswered(it, forms)).toEqual(["Push", "Who"]);
    expect(answersOf(it, forms).q3).toEqual({ picks: ["lint", "e2e"] });
  });

  it("a task card is its own group, also on the home", () => {
    expect(groupOf({ key: "x", state: "open", card: { kind: "task" } })).toBe("task");
    expect(groupOf({ key: "x", state: "decided", card: { kind: "task" } })).toBe("wait");
    expect(homeOf(deskPayload(null, 1, "idle", FORM_ORDER)).tasks.map((t) => t.key)).toEqual(["w14"]);
  });
});
